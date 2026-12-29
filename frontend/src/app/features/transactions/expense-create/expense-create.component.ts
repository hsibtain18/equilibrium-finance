import { NgTemplateOutlet } from '@angular/common';
import { Component, OnInit, computed, inject, signal } from '@angular/core';
import { toSignal } from '@angular/core/rxjs-interop';
import { FormBuilder, FormControl, FormsModule, ReactiveFormsModule, Validators } from '@angular/forms';
import { ActivatedRoute, Router, RouterLink } from '@angular/router';

import { forkJoin } from 'rxjs';

import { AuthService } from '../../../core/auth/auth.service';
import { AvatarComponent } from '../../../shared/avatar/avatar.component';
import { SkeletonComponent } from '../../../shared/skeleton/skeleton.component';
import { MerchantSuggestionsComponent } from '../../../shared/merchant-suggestions/merchant-suggestions.component';
import { SampleBannerComponent, isSampleLock } from '../../../shared/sample-banner/sample-banner.component';
import { AiAvailabilityService } from '../../../core/api/ai-availability.service';
import { OfflineSyncService } from '../../../core/offline/offline-sync.service';
import { SmartMatchComponent } from '../../../shared/smart-match/smart-match.component';

import {
  AccountPublic,
  CategoryPublic,
  GroupPublic,
  MerchantSuggestion,
  PersonPublic,
  SplitLine,
  TransactionPublic,
} from '../../../core/api/ledger.models';
import { LedgerService, RichExpensePayload } from '../../../core/api/ledger.service';
import { apiErrorMessage } from '../../../core/api/api-status.service';
import { CurrencyService } from '../../../core/currency/currency.service';
import { MoneyPipe } from '../../../shared/money/money.pipe';
import { MoneyInputDirective } from '../../../shared/money/money-input.directive';
import { formatAmount, formatForInput, formatTyping, parseMoney } from '../../../shared/money/money-format';
import { ToastService } from '../../../shared/toast/toast.service';
import { localToday } from '../../../shared/date/local-date';

type SplitMode = 'equal' | 'exact' | 'percent' | 'shares';

function round2(n: number): number {
  return Math.round(n * 100) / 100;
}

/** Split `total` across `keys` in whole paisa; the last one absorbs the rounding. */
function distribute(total: number, keys: string[]): Record<string, number> {
  const each = round2(total / keys.length);
  let used = 0;
  return Object.fromEntries(
    keys.map((k, i) => {
      const v = i === keys.length - 1 ? round2(total - used) : each;
      used += v;
      return [k, v];
    }),
  );
}

@Component({
  selector: 'app-expense-create',
  standalone: true,
  imports: [
    AvatarComponent,
    SkeletonComponent,
    MoneyPipe,
    MoneyInputDirective,
    FormsModule,
    NgTemplateOutlet,
    ReactiveFormsModule,
    RouterLink,
    SampleBannerComponent,
    MerchantSuggestionsComponent,
    SmartMatchComponent,
  ],
  templateUrl: './expense-create.component.html',
  styleUrl: './expense-create.component.scss',
})
export class ExpenseCreateComponent implements OnInit {
  protected readonly cur = inject(CurrencyService);
  private readonly fb = inject(FormBuilder);
  private readonly ledger = inject(LedgerService);
  private readonly router = inject(Router);
  private readonly route = inject(ActivatedRoute);
  protected readonly auth = inject(AuthService);
  readonly ai = inject(AiAvailabilityService);
  private readonly offline = inject(OfflineSyncService);
  private readonly toast = inject(ToastService);

  /** Set when the form was opened to change a saved expense. */
  readonly editId = this.route.snapshot.paramMap.get('id');
  /** The expense being changed; the form stays hidden until it has loaded. */
  readonly original = signal<TransactionPublic | null>(null);
  private readonly originalSplit = signal<SplitLine[]>([]);
  readonly hasUploadedReceipt = computed(() => !!this.original()?.receipt_url?.startsWith('/api/'));

  readonly accounts = signal<AccountPublic[]>([]);
  readonly categories = signal<CategoryPublic[]>([]);
  readonly people = signal<PersonPublic[]>([]);
  /** Friends, plus anyone in the saved split who has since left the friends list. */
  readonly everyone = computed<{ id: string; display_name: string; avatar_url?: string | null }[]>(() => {
    const people = this.people();
    const gone = this.originalSplit().filter((l) => l.person_id && !people.some((p) => p.id === l.person_id));
    return [...people, ...gone.map((l) => ({ id: l.person_id!, display_name: l.name, avatar_url: l.avatar_url }))];
  });
  readonly peopleState = signal<'loading' | 'ready' | 'error'>('loading');
  readonly groups = signal<GroupPublic[]>([]);
  readonly splitWith = signal<string[]>([]);
  readonly coPayers = signal<string[]>([]);
  readonly splitMode = signal<SplitMode>('equal');
  readonly submitting = signal(false);
  readonly preview = signal(false);
  readonly error = signal<string | null>(null);
  readonly receiptFile = signal<File | null>(null);

  readonly form = this.fb.nonNullable.group({
    account_id: ['', Validators.required],
    category_id: [''],
    group_id: [''],
    // Starts empty (not 0) so typing "123" gives 123, not "0123".
    amount: new FormControl<number | null>(null, [Validators.required, Validators.min(0.01)]),
    occurred_on: [localToday(), Validators.required],
    merchant: [''],
    note: [''],
    tags: [''],
    receipt_url: [''],
  });

  private readonly amount = toSignal(this.form.controls.amount.valueChanges, { initialValue: 0 });
  readonly categoryId = toSignal(this.form.controls.category_id.valueChanges, { initialValue: '' });
  readonly accountId = toSignal(this.form.controls.account_id.valueChanges, { initialValue: '' });
  readonly merchant = toSignal(this.form.controls.merchant.valueChanges, { initialValue: '' });
  readonly merchantFocused = signal(false);

  readonly participants = computed(() => (this.splitWith().length ? this.splitWith().length + 1 : 0));
  readonly eachShare = computed(() => {
    const n = this.participants();
    return n ? Math.round((Number(this.amount()) / n) * 100) / 100 : 0;
  });

  /** Keys of everyone in the split: 'me' plus each friend's id. */
  readonly keys = computed(() => (this.splitWith().length ? ['me', ...this.splitWith()] : []));
  /**
   * Values the user has typed, in the current mode's unit: rupees (exact),
   * percent (percent) or share count (shares). Once any is set, the split is custom.
   */
  private readonly custom = signal<Record<string, number>>({});
  /** Fields the user edited by hand: "settle" never touches these. */
  readonly locked = signal<string[]>([]);
  /** Raw text of edited inputs, so typing "12." is not rewritten under the cursor. */
  private readonly drafts = signal<Record<string, string>>({});

  readonly isCustom = computed(() => Object.keys(this.custom()).length > 0);
  /** What the per-person values must add up to: the total, 100 %, or nothing (shares). */
  readonly target = computed(() => {
    const mode = this.splitMode();
    if (mode === 'percent') return 100;
    if (mode === 'shares') return null;
    return Number(this.amount()) || 0;
  });
  /** Per-person values in the current mode's unit. */
  readonly values = computed<Record<string, number>>(() => {
    const keys = this.keys();
    if (!keys.length) return {};
    if (this.isCustom()) {
      const custom = this.custom();
      return Object.fromEntries(keys.map((k) => [k, custom[k] ?? 0]));
    }
    if (this.splitMode() === 'shares') return Object.fromEntries(keys.map((k) => [k, 1]));
    const target = this.splitMode() === 'percent' ? 100 : Number(this.amount()) || 0;
    return distribute(target, keys);
  });
  /** Per-person rupee amounts, whatever the mode. */
  readonly amounts = computed<Record<string, number>>(() => {
    const keys = this.keys();
    const values = this.values();
    const total = Number(this.amount()) || 0;
    const mode = this.splitMode();
    if (mode === 'exact' || mode === 'equal') return values;
    const base = mode === 'percent' ? 100 : keys.reduce((s, k) => s + (values[k] ?? 0), 0);
    return Object.fromEntries(keys.map((k) => [k, base ? round2((total * (values[k] ?? 0)) / base) : 0]));
  });
  /** Target minus everything assigned; non-zero means the split does not add up yet. */
  readonly unsettled = computed(() => {
    const target = this.target();
    if (!this.keys().length || target === null) return 0;
    const assigned = Object.values(this.values()).reduce((a, b) => a + b, 0);
    return round2(target - assigned);
  });
  readonly unlockedKeys = computed(() => this.keys().filter((k) => !this.locked().includes(k)));

  /** Short label for the unit typed into each row. */
  readonly unit = computed(() => {
    const mode = this.splitMode();
    return mode === 'percent' ? '%' : mode === 'shares' ? '×' : this.cur.symbol();
  });

  /** True when each row is typed as an amount of money (not a percentage or a share count). */
  readonly isMoney = computed(() => this.splitMode() !== 'percent' && this.splitMode() !== 'shares');

  /** How the unsettled remainder reads in the current unit. */
  unsettledText(): string {
    const v = Math.abs(this.unsettled());
    return this.splitMode() === 'percent' ? `${formatAmount(v)}%` : this.cur.format(v);
  }

  inputText(key: string): string {
    const v = this.values()[key];
    return this.drafts()[key] ?? (v ? formatForInput(v, this.inputDecimals()) : '');
  }

  inputDecimals(): number {
    return this.splitMode() === 'shares' ? 0 : 2;
  }

  editAmount(key: string, typed: string): void {
    if (this.splitMode() === 'equal') this.splitMode.set('exact');
    const text = formatTyping(typed, this.inputDecimals());
    const raw = Math.max(0, parseMoney(text) ?? 0);
    const value = this.splitMode() === 'shares' ? Math.round(raw) : round2(raw);
    const base = this.isCustom() ? this.custom() : this.values();
    this.custom.set({ ...base, [key]: value });
    this.drafts.update((d) => ({ ...d, [key]: text }));
    this.locked.update((l) => (l.includes(key) ? l : [...l, key]));
  }

  /** Give whatever is still unassigned to everyone you did not edit. */
  settleRest(): void {
    const free = this.unlockedKeys();
    const target = this.target();
    if (!free.length || target === null) return;
    const values = this.values();
    const lockedSum = this.locked().reduce((sum, k) => sum + (values[k] ?? 0), 0);
    const remaining = round2(target - lockedSum);
    if (remaining < 0) return;
    this.custom.set({ ...values, ...distribute(remaining, free) });
    this.drafts.set({});
  }

  private resetCustom(): void {
    this.custom.set({});
    this.locked.set([]);
    this.drafts.set({});
  }

  ngOnInit(): void {
    // Fetch the form data in parallel with the sample-lock check; waiting for it first
    // added a full database round trip before anything could appear.
    this.loadFormData();
    if (this.editId) this.loadExpense(this.editId);
    this.ledger.getOnboardingStatus().subscribe({
      next: (ob) => this.preview.set(ob.sample_data_active),
      error: (err) => {
        // No connection is not a reason to leave: the entry can be saved on the phone, and the
        // server still refuses writes to sample data when it is sent.
        if (err?.status === 0 || err?.status >= 500) return;
        // Fail closed: unknown sample-lock status → send home instead of inviting writes.
        this.error.set('Could not verify ledger status. Try again from Home.');
        void this.router.navigateByUrl('/home');
      },
    });
  }

  private loadExpense(id: string): void {
    forkJoin([this.ledger.getTransaction(id), this.ledger.listSplits(id)]).subscribe({
      next: ([txn, lines]) => {
        if (txn.txn_type !== 'expense' || txn.can_edit === false) {
          void this.router.navigate(['/transactions', id], { replaceUrl: true });
          return;
        }
        this.form.patchValue({
          account_id: txn.account_id,
          category_id: txn.category_id ?? '',
          group_id: txn.group_id ?? '',
          amount: Number(txn.amount),
          occurred_on: txn.occurred_on,
          merchant: txn.merchant ?? '',
          note: txn.note ?? '',
          tags: txn.tags ?? '',
          receipt_url: txn.receipt_url?.startsWith('/api/') ? '' : (txn.receipt_url ?? ''),
        });
        this.fillSplit(lines);
        this.original.set(txn);
      },
      error: (err) => this.error.set(apiErrorMessage(err, 'Could not load this expense.')),
    });
  }

  /** Put a saved split back into the form the way it was entered. */
  private fillSplit(lines: SplitLine[]): void {
    this.originalSplit.set(lines);
    const friends = lines.filter((l) => l.person_id);
    if (!friends.length) return;
    this.splitWith.set(friends.map((l) => l.person_id!));
    const payers = friends.filter((l) => l.is_payer);
    this.coPayers.set(payers.map((l) => l.person_id!));
    this.paidDrafts.set(Object.fromEntries(payers.map((l) => [l.person_id!, formatForInput(Number(l.paid))])));

    const type = lines[0].share_type;
    if (type === 'equal' && lines.some((l) => l.is_you)) return;
    // Percentages are not stored, so those come back as the amounts they worked out to.
    const mode: SplitMode = type === 'shares' ? 'shares' : 'exact';
    this.splitMode.set(mode);
    this.custom.set({
      me: 0,
      ...Object.fromEntries(
        lines.map((l) => [l.person_id ?? 'me', mode === 'shares' ? (l.shares ?? 1) : Number(l.amount)]),
      ),
    });
  }

  private loadFormData(): void {
    const query = this.route.snapshot.queryParamMap;
    const amount = Number(query.get('amount'));
    if (amount > 0) this.form.patchValue({ amount });
    if (query.get('merchant')) this.form.patchValue({ merchant: query.get('merchant')! });

    this.ledger.listAccounts().subscribe({
      next: (accounts) => {
        this.accounts.set(accounts);
        const wanted = query.get('account');
        if (wanted && accounts.some((a) => a.id === wanted)) {
          this.form.controls.account_id.setValue(wanted);
        } else if (accounts.length && !this.form.controls.account_id.value) {
          this.form.controls.account_id.setValue(accounts[0].id);
        }
      },
      error: (err) => this.error.set(apiErrorMessage(err, 'Could not load your accounts.')),
    });
    this.ledger.listCategories('expense').subscribe({
      next: (categories) => {
        this.categories.set(categories);
        const wanted = query.get('category');
        if (wanted && categories.some((c) => c.id === wanted)) this.form.patchValue({ category_id: wanted });
      },
    });
    this.loadPeople();
    this.ledger.listGroups().subscribe((g) => {
      this.groups.set(g);
      const groupId = this.route.snapshot.queryParamMap.get('group');
      if (groupId && g.some((x) => x.id === groupId)) this.form.patchValue({ group_id: groupId });
    });
  }

  loadPeople(): void {
    this.peopleState.set('loading');
    this.ledger.listPeople().subscribe({
      next: (p) => {
        this.people.set(p);
        this.peopleState.set('ready');
      },
      error: () => this.peopleState.set('error'),
    });
  }

  pickMerchant(item: MerchantSuggestion): void {
    this.form.controls.merchant.setValue(item.name);
  }

  accountIcon(type: string): string {
    switch (type) {
      case 'cash':
        return 'payments';
      case 'wallet':
        return 'account_balance_wallet';
      case 'credit':
        return 'credit_card';
      default:
        return 'account_balance';
    }
  }

  // ---- Split by items (restaurant bills): who had what, tax and tip shared in proportion ----
  readonly itemsOpen = signal(false);
  readonly items = signal<{ name: string; price: number | null; who: string[] }[]>([{ name: '', price: null, who: [] }]);
  readonly extra = signal<number | null>(null);
  readonly itemsTotal = computed(
    () => round2(this.items().reduce((s, i) => s + (i.price ?? 0), 0) + (this.extra() ?? 0)),
  );

  nameOf(key: string): string {
    if (key === 'me') return 'You';
    return this.everyone().find((p) => p.id === key)?.display_name ?? 'Friend';
  }

  addItem(): void {
    this.items.update((l) => [...l, { name: '', price: null, who: [] }]);
  }

  removeItem(index: number): void {
    this.items.update((l) => (l.length > 1 ? l.filter((_, i) => i !== index) : l));
  }

  editItem(index: number, patch: Partial<{ name: string; price: number | null }>): void {
    this.items.update((l) => l.map((it, i) => (i === index ? { ...it, ...patch } : it)));
  }

  /** An item with nobody ticked is shared by everyone. */
  toggleItemPerson(index: number, key: string): void {
    this.items.update((l) =>
      l.map((it, i) =>
        i !== index ? it : { ...it, who: it.who.includes(key) ? it.who.filter((k) => k !== key) : [...it.who, key] },
      ),
    );
  }

  applyItems(): void {
    const keys = this.keys();
    if (!keys.length) return;
    const owed: Record<string, number> = Object.fromEntries(keys.map((k) => [k, 0]));
    for (const item of this.items()) {
      const price = item.price ?? 0;
      if (price <= 0) continue;
      const sharers = item.who.length ? item.who.filter((k) => keys.includes(k)) : keys;
      const each = price / (sharers.length || keys.length);
      for (const k of sharers.length ? sharers : keys) owed[k] += each;
    }
    const subtotal = keys.reduce((s, k) => s + owed[k], 0);
    const extra = this.extra() ?? 0;
    if (extra > 0) {
      for (const k of keys) owed[k] += subtotal > 0 ? (extra * owed[k]) / subtotal : extra / keys.length;
    }
    const total = round2(subtotal + extra);
    if (total <= 0) return;
    const amounts = Object.fromEntries(keys.map((k) => [k, round2(owed[k])])) as Record<string, number>;
    const drift = round2(total - Object.values(amounts).reduce((a, b) => a + b, 0));
    if (drift !== 0) {
      const biggest = keys.reduce((a, b) => (amounts[b] > amounts[a] ? b : a));
      amounts[biggest] = round2(amounts[biggest] + drift);
    }
    this.form.controls.amount.setValue(total);
    this.resetCustom();
    this.splitMode.set('exact');
    this.custom.set(amounts);
    this.locked.set([...keys]);
    this.itemsOpen.set(false);
  }

  setMode(mode: SplitMode): void {
    if (mode !== this.splitMode()) this.resetCustom();
    this.splitMode.set(mode);
  }

  readonly pickerOpen = signal(false);
  readonly pickerQuery = signal('');
  readonly pending = signal<string[]>([]);

  /** Friends not in the split yet, narrowed by the search box. */
  readonly pickable = computed(() => {
    const q = this.pickerQuery().trim().toLowerCase();
    const added = this.splitWith();
    return this.people().filter(
      (p) => !added.includes(p.id) && (!q || p.display_name.toLowerCase().includes(q)),
    );
  });

  /** Everyone in the split must be accounted for before the expense can be saved. */
  readonly splitIncomplete = computed(() => this.keys().length > 0 && this.unsettled() !== 0);

  openPicker(): void {
    this.pending.set([]);
    this.pickerQuery.set('');
    this.pickerOpen.set(true);
  }

  closePicker(): void {
    this.pickerOpen.set(false);
  }

  togglePending(id: string, checked: boolean): void {
    this.pending.update((ids) => (checked ? Array.from(new Set([...ids, id])) : ids.filter((x) => x !== id)));
  }

  addPending(): void {
    const ids = this.pending();
    if (ids.length) {
      this.resetCustom();
      this.splitWith.update((cur) => Array.from(new Set([...cur, ...ids])));
    }
    this.pickerOpen.set(false);
  }

  /**
   * Take someone out of the split. Everyone else keeps the amount they had, so the
   * removed share shows up as unsettled until it is given to someone.
   */
  removePerson(id: string): void {
    const remaining = this.splitWith().filter((x) => x !== id);
    const kept = Object.fromEntries(Object.entries(this.values()).filter(([k]) => k !== id));
    this.coPayers.update((ids) => ids.filter((x) => x !== id));
    this.paidDrafts.update((d) => Object.fromEntries(Object.entries(d).filter(([k]) => k !== id)));
    this.splitWith.set(remaining);
    if (!remaining.length) {
      this.resetCustom();
      this.splitMode.set('equal');
      return;
    }
    if (this.splitMode() === 'equal') this.splitMode.set('exact');
    this.custom.set(kept);
    this.locked.update((l) => l.filter((k) => k !== id));
    this.drafts.update((d) => Object.fromEntries(Object.entries(d).filter(([k]) => k !== id)));
  }

  togglePayer(id: string, checked: boolean): void {
    this.coPayers.update((ids) =>
      checked ? Array.from(new Set([...ids, id])) : ids.filter((x) => x !== id),
    );
    if (!checked) this.paidDrafts.update((d) => Object.fromEntries(Object.entries(d).filter(([k]) => k !== id)));
  }

  /** Cash each co-payer says they handed over, as typed. Blank means "paid their share". */
  readonly paidDrafts = signal<Record<string, string>>({});

  paidText(id: string): string {
    return this.paidDrafts()[id] ?? '';
  }

  setPaid(id: string, typed: string): void {
    this.paidDrafts.update((d) => ({ ...d, [id]: formatTyping(typed) }));
  }

  paidHint(id: string): string {
    return formatForInput(this.amounts()[id]) || '0.00';
  }

  /** Rupees a co-payer handed over, or undefined to let the server use their share. */
  private coPaid(personId: string | null, coPayers: string[]): number | undefined {
    if (!personId || !coPayers.includes(personId)) return undefined;
    const n = parseMoney(this.paidDrafts()[personId]) ?? 0;
    return n > 0 ? round2(n) : undefined;
  }

  onReceiptPicked(event: Event): void {
    const input = event.target as HTMLInputElement;
    this.receiptFile.set(input.files?.[0] ?? null);
  }

  submit(): void {
    if (this.preview()) return;
    if (this.form.invalid || this.submitting()) {
      this.form.markAllAsTouched();
      return;
    }
    if (this.keys().length && this.unsettled() !== 0) {
      this.error.set('The split does not add up to the total yet. Settle the remaining amount first.');
      return;
    }
    if (this.keys().length && !Object.values(this.values()).some((v) => v > 0)) {
      this.error.set('Give at least one person a share of the bill.');
      return;
    }
    this.submitting.set(true);
    this.error.set(null);
    const value = this.form.getRawValue();
    const amount = Number(value.amount);
    const others = this.splitWith();
    const mode = this.splitMode();
    const coPayers = this.coPayers();

    let splits: {
      person_id?: string | null;
      user_id?: string | null;
      amount?: number;
      percent?: number;
      shares?: number;
      is_payer?: boolean;
      paid_amount?: number;
    }[] = [];

    if (others.length) {
      const participants = [null, ...others] as (string | null)[];
      if (mode === 'equal') {
        splits = participants.map((person_id) => ({
          person_id,
          shares: 1,
          is_payer: person_id ? coPayers.includes(person_id) : false,
          paid_amount: this.coPaid(person_id, coPayers),
        }));
      } else {
        // The API rejects zero lines, so people set to 0 are simply left out of the split.
        const values = this.values();
        const field = mode === 'shares' ? 'shares' : mode === 'percent' ? 'percent' : 'amount';
        splits = participants
          .filter((person_id) => (values[person_id ?? 'me'] ?? 0) > 0)
          .map((person_id) => ({
            person_id,
            [field]: values[person_id ?? 'me'],
            is_payer: person_id ? coPayers.includes(person_id) : false,
            paid_amount: this.coPaid(person_id, coPayers),
          }));
      }
    }

    const body: RichExpensePayload = {
      client_key: crypto.randomUUID(),
      account_id: value.account_id,
      category_id: value.category_id || null,
      group_id: value.group_id || null,
      amount,
      occurred_on: value.occurred_on,
      merchant: value.merchant || null,
      note: value.note || null,
      tags: value.tags || null,
      receipt_url: value.receipt_url || null,
      split_mode: others.length ? mode : 'exact',
      payer_person_ids: coPayers,
      splits,
    };

    if (this.editId) {
      this.saveChanges(this.editId, body);
      return;
    }

    if (typeof navigator !== 'undefined' && navigator.onLine === false) {
      this.saveOnDevice(body);
      return;
    }

    this.ledger
      .createRichExpense(body)
      .subscribe({
        next: (txn) => {
          const file = this.receiptFile();
          if (!file) {
            this.submitting.set(false);
            void this.router.navigateByUrl('/home');
            return;
          }
          this.ledger.uploadReceipt(txn.id, file).subscribe({
            next: () => {
              this.submitting.set(false);
              void this.router.navigateByUrl(`/transactions/${txn.id}`);
            },
            error: (err) => {
              this.submitting.set(false);
              this.error.set(apiErrorMessage(err, 'Expense saved, but receipt upload failed.'));
            },
          });
        },
        error: (err) => {
          // No connection: keep the expense on this phone and send it when we are back online.
          if (err?.status === 0) {
            this.saveOnDevice(body);
            return;
          }
          this.submitting.set(false);
          const detail = apiErrorMessage(err, 'Could not save expense.');
          if (isSampleLock(err)) {
            this.preview.set(true);
            return;
          }
          this.error.set(detail);
        },
      });
  }

  private saveChanges(id: string, body: RichExpensePayload): void {
    const splits = body.splits ?? [];
    const done = () => {
      this.submitting.set(false);
      this.toast.show('Expense updated.');
      void this.router.navigate(['/transactions', id], { replaceUrl: true });
    };
    this.ledger
      .updateTransaction(id, {
        account_id: body.account_id,
        category_id: body.category_id ?? null,
        group_id: body.group_id ?? null,
        amount: body.amount,
        occurred_on: body.occurred_on,
        merchant: body.merchant ?? '',
        note: body.note ?? '',
        tags: body.tags ?? '',
        ...(this.hasUploadedReceipt() ? {} : { receipt_url: body.receipt_url ?? '' }),
        ...(splits.length || this.originalSplit().length ? { split_mode: body.split_mode, splits } : {}),
      })
      .subscribe({
        next: () => {
          const file = this.receiptFile();
          if (!file) {
            done();
            return;
          }
          this.ledger.uploadReceipt(id, file).subscribe({
            next: done,
            error: (err) => {
              this.submitting.set(false);
              this.error.set(apiErrorMessage(err, 'Changes saved, but receipt upload failed.'));
            },
          });
        },
        error: (err) => {
          this.submitting.set(false);
          if (isSampleLock(err)) {
            this.preview.set(true);
            return;
          }
          this.error.set(
            err?.status === 0
              ? "You're offline. Changes to a saved expense need a connection."
              : apiErrorMessage(err, 'Could not save your changes.'),
          );
        },
      });
  }

  /** Local-first save: the expense (splits included) is stored on the device and synced automatically. */
  private saveOnDevice(body: RichExpensePayload): void {
    this.offline.enqueueRichExpense(body).subscribe({
      next: () => {
        this.submitting.set(false);
        this.toast.show(
          this.receiptFile()
            ? 'Saved on this phone without the receipt. Add the photo after it syncs.'
            : 'Saved on this phone. It syncs when you are online.',
        );
        void this.router.navigateByUrl('/transactions');
      },
      error: () => {
        this.submitting.set(false);
        this.error.set("You're offline and this couldn't be saved on the phone. Try again.");
      },
    });
  }
}
