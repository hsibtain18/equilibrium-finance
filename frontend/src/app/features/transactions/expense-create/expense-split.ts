import { Injectable, computed, inject, signal } from '@angular/core';
import { toSignal } from '@angular/core/rxjs-interop';
import { FormControl, Validators } from '@angular/forms';

import { PersonPublic, SplitLine } from '../../../core/api/ledger.models';
import { LedgerService, RichExpensePayload } from '../../../core/api/ledger.service';
import { CurrencyService } from '../../../core/currency/currency.service';
import { formatAmount, formatForInput, formatTyping, parseMoney } from '../../../shared/money/money-format';
import { t } from '../../../core/i18n/t';

export type SplitMode = 'equal' | 'exact' | 'percent' | 'shares';

export function round2(n: number): number {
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

/** Who shares the expense and how much each person owes. One instance per open expense form. */
@Injectable()
export class ExpenseSplit {
  private readonly cur = inject(CurrencyService);
  private readonly ledger = inject(LedgerService);

  /** The bill's total. Starts empty (not 0) so typing "123" gives 123, not "0123". */
  readonly total = new FormControl<number | null>(null, [Validators.required, Validators.min(0.01)]);
  private readonly amount = toSignal(this.total.valueChanges, { initialValue: 0 });

  /** The split as it was saved, when changing an expense. */
  readonly saved = signal<SplitLine[]>([]);
  readonly people = signal<PersonPublic[]>([]);
  /** Friends, plus anyone in the saved split who has since left the friends list. */
  readonly everyone = computed<{ id: string; display_name: string; avatar_url?: string | null }[]>(() => {
    const people = this.people();
    const gone = this.saved().filter((l) => l.person_id && !people.some((p) => p.id === l.person_id));
    return [...people, ...gone.map((l) => ({ id: l.person_id!, display_name: l.name, avatar_url: l.avatar_url }))];
  });
  readonly peopleState = signal<'loading' | 'ready' | 'error'>('loading');
  readonly splitWith = signal<string[]>([]);
  readonly coPayers = signal<string[]>([]);
  readonly splitMode = signal<SplitMode>('equal');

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

  resetCustom(): void {
    this.custom.set({});
    this.locked.set([]);
    this.drafts.set({});
  }

  /** Put a saved split back into the form the way it was entered. */
  fill(lines: SplitLine[]): void {
    this.saved.set(lines);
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

  nameOf(key: string): string {
    if (key === 'me') return t('You');
    return this.everyone().find((p) => p.id === key)?.display_name ?? t('Friend');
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

  /** The split as the API wants it; empty when the expense is not shared. */
  payload(): NonNullable<RichExpensePayload['splits']> {
    const others = this.splitWith();
    if (!others.length) return [];
    const mode = this.splitMode();
    const coPayers = this.coPayers();
    const paid = (person_id: string | null) => ({
      is_payer: person_id ? coPayers.includes(person_id) : false,
      paid_amount: this.coPaid(person_id, coPayers),
    });
    const everyone = [null, ...others] as (string | null)[];
    if (mode === 'equal') return everyone.map((person_id) => ({ person_id, shares: 1, ...paid(person_id) }));
    // The API rejects zero lines, so people set to 0 are simply left out of the split.
    const values = this.values();
    const field = mode === 'exact' ? 'amount' : mode;
    return everyone
      .filter((person_id) => (values[person_id ?? 'me'] ?? 0) > 0)
      .map((person_id) => ({ person_id, [field]: values[person_id ?? 'me'], ...paid(person_id) }));
  }

  /** Give everyone a fixed amount, e.g. worked out from the items on the bill. */
  setExact(amounts: Record<string, number>): void {
    this.resetCustom();
    this.splitMode.set('exact');
    this.custom.set(amounts);
    this.locked.set(Object.keys(amounts));
  }
}
