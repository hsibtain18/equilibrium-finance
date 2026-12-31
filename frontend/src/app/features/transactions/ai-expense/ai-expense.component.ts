import { Component, OnInit, computed, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { Router, RouterLink } from '@angular/router';
import { catchError, firstValueFrom, of } from 'rxjs';

import { AiAvailabilityService } from '../../../core/api/ai-availability.service';
import {
  AccountPublic,
  AiDraft,
  AiDraftKind,
  AiQuota,
  AskResponse,
  CategoryPublic,
  PersonRef,
} from '../../../core/api/ledger.models';
import { LedgerService } from '../../../core/api/ledger.service';
import { AiPlanComponent } from '../ai-plan/ai-plan.component';
import { SampleBannerComponent, isSampleLock } from '../../../shared/sample-banner/sample-banner.component';
import { apiErrorMessage } from '../../../core/api/api-status.service';
import { CurrencyService } from '../../../core/currency/currency.service';
import { MoneyPipe } from '../../../shared/money/money.pipe';
import { MoneyInputDirective } from '../../../shared/money/money-input.directive';
import { localToday } from '../../../shared/date/local-date';
import { t } from '../../../core/i18n/t';
import { TPipe } from '../../../core/i18n/t.pipe';
import { PlanService } from '../../../core/plan/plan.service';
import { SampleLockService } from '../../../core/onboarding/sample-lock.service';

export interface EditableDraft {
  /** Set on first save; see `client_key` on the create payloads. */
  client_key?: string;
  kind: AiDraftKind;
  amount: number;
  occurred_on: string;
  merchant: string;
  note: string;
  account_id: string;
  to_account_id: string;
  category_id: string;
  split_with: PersonRef[];
  person_name: string;
  person_id: string | null;
  iou_direction: 'they_owe' | 'i_owe';
  memory_applied: boolean;
  confidence: number;
  warnings: string[];
  saved: boolean;
  error: string | null;
}

const ASK_EXAMPLES = [
  'How much did I spend on food this month?',
  'Who owes me?',
  'Top categories last month',
  'pichle hafte kitna kharcha hua?',
];

@Component({
  selector: 'app-ai-expense',
  standalone: true,
  imports: [TPipe, MoneyInputDirective, MoneyPipe, FormsModule, RouterLink, SampleBannerComponent, AiPlanComponent],
  templateUrl: './ai-expense.component.html',
  styleUrl: './ai-expense.component.scss',
})
export class AiExpenseComponent implements OnInit {
  private readonly sampleLock = inject(SampleLockService);
  protected readonly cur = inject(CurrencyService);

  get placeholderExample(): string {
    const i = this.cur.info();
    const n = (v: number) => Math.round(v * i.scale);
    return `e.g. lunch ${n(850)} cash and uber ${n(300)} · dinner ${n(4000)} split with ${i.friend} and Sara · ${i.bank} to ${i.wallet} ${n(2000)} · ${i.friend} owes me ${n(500)}`;
  }
  private readonly ledger = inject(LedgerService);
  private readonly router = inject(Router);
  private readonly limits = inject(PlanService);
  readonly ai = inject(AiAvailabilityService);

  readonly accounts = signal<AccountPublic[]>([]);
  readonly categories = signal<CategoryPublic[]>([]);
  readonly tab = signal<'log' | 'ask' | 'plan'>('log');
  readonly step = signal<'compose' | 'confirm'>('compose');
  readonly drafts = signal<EditableDraft[]>([]);
  readonly parseMeta = signal<{ source: string; model: string | null } | null>(null);
  readonly quota = signal<AiQuota | null>(null);
  readonly parsing = signal(false);
  readonly submitting = signal(false);
  readonly preview = signal(false);
  readonly error = signal<string | null>(null);

  readonly askExamples = ASK_EXAMPLES;
  readonly asking = signal(false);
  readonly askResult = signal<AskResponse | null>(null);
  readonly askError = signal<string | null>(null);

  text = '';
  question = '';

  readonly pendingCount = computed(() => this.drafts().filter((d) => !d.saved).length);
  readonly quotaBlocked = computed(() => {
    const q = this.quota();
    return !!q && q.enforced && q.remaining <= 0;
  });

  /** Writing drafts is off without a connection or once the queries are used up. Asking is free. */
  readonly logOff = computed(() => !this.ai.reachable() || this.quotaBlocked());

  explainQuota(): void {
    void this.limits.explain(t('{0}.', this.quotaLabel()));
  }

  ngOnInit(): void {
    this.limits.load();
    this.ai.refresh();
    this.refreshQuota();
    this.ledger.getOnboardingStatus().subscribe({
      next: (ob) => {
        this.preview.set(ob.sample_data_active);
        this.loadFormData();
      },
      error: (err) => {
        if (err?.status === 0) {
          this.error.set(t('AI entry needs a connection. Use Log expense to save it on this phone.'));
          return;
        }
        this.error.set(t('Could not verify ledger status.'));
        void this.router.navigateByUrl('/home');
      },
    });
  }

  private loadFormData(): void {
    this.ledger.listAccounts().subscribe({ next: (accounts) => this.accounts.set(accounts) });
    this.ledger.listCategories().subscribe({ next: (categories) => this.categories.set(categories) });
  }

  refreshQuota(): void {
    this.ledger.getAiQuota().subscribe({ next: (q) => this.quota.set(q), error: () => undefined });
  }

  quotaLabel(): string {
    const q = this.quota();
    if (!q) return t('Checking your AI queries…');
    if (!q.enforced) return t('AI queries are not limited right now');
    if (q.remaining > 0) {
      return t('{0} of {1} AI queries left (resets {2} h after each use)', q.remaining, q.limit, q.window_hours);
    }
    const when = q.next_available_at ? this.waitLabel(q.next_available_at) : 'soon';
    return t('All {0} AI queries used. Next one {1}', q.limit, when);
  }

  private waitLabel(iso: string): string {
    const minutes = Math.max(Math.ceil((new Date(iso).getTime() - Date.now()) / 60000), 1);
    const h = Math.floor(minutes / 60);
    const m = minutes % 60;
    if (h && m) return t('in {0} h {1} min', h, m);
    return h ? t('in {0} h', h) : t('in {0} min', m);
  }

  statusLabel(): string {
    if (this.ai.offline()) return t("AI needs a connection. You're offline.");
    const status = this.ai.status();
    if (!status) return t('Checking AI…');
    if (status.llm_reachable) return t('AI ready · {0}', status.model);
    return t("The AI model isn't responding, so AI is off.");
  }

  categoriesFor(kind: AiDraftKind): CategoryPublic[] {
    const wanted = kind === 'income' ? 'income' : 'expense';
    return this.categories().filter((c) => c.kind === wanted);
  }

  myShare(draft: EditableDraft): number {
    return draft.amount / (draft.split_with.length + 1);
  }

  parse(): void {
    const text = this.text.trim();
    if (!this.ai.reachable() || text.length < 3 || this.parsing()) return;
    if (this.quotaBlocked()) return this.explainQuota();
    this.parsing.set(true);
    this.error.set(null);
    this.ledger.parseExpenseText(text).subscribe({
      next: (res) => {
        this.parsing.set(false);
        this.drafts.set(res.drafts.map((d) => this.toEditable(d)));
        this.parseMeta.set({ source: res.source, model: res.model });
        this.step.set('confirm');
        this.refreshQuota();
      },
      error: (err) => {
        this.parsing.set(false);
        this.error.set(apiErrorMessage(err, t('Could not parse that text.')));
        this.refreshQuota();
      },
    });
  }

  private toEditable(d: AiDraft): EditableDraft {
    const amount = d.amount == null ? 0 : Number(d.amount);
    const fallbackAccount = this.accounts().length === 1 ? this.accounts()[0].id : '';
    return {
      kind: d.kind,
      amount: Number.isFinite(amount) ? amount : 0,
      occurred_on: d.occurred_on || localToday(),
      merchant: d.merchant ?? '',
      note: d.note ?? '',
      account_id: d.account_id ?? fallbackAccount,
      to_account_id: d.to_account_id ?? '',
      category_id: d.category_id ?? '',
      split_with: [...(d.split_with ?? [])],
      person_name: d.person?.name ?? '',
      person_id: d.person?.person_id ?? null,
      iou_direction: d.iou_direction ?? 'they_owe',
      memory_applied: d.memory_applied,
      confidence: d.confidence,
      warnings: d.warnings ?? [],
      saved: false,
      error: null,
    };
  }

  removeDraft(index: number): void {
    this.drafts.update((list) => list.filter((_, i) => i !== index));
    if (!this.drafts().length) this.backToCompose();
  }

  removeSplitPerson(draft: EditableDraft, index: number): void {
    draft.split_with = draft.split_with.filter((_, i) => i !== index);
  }

  onPersonNameChange(draft: EditableDraft): void {
    draft.person_id = null;
  }

  backToCompose(): void {
    this.step.set('compose');
    this.error.set(null);
  }

  validationError(d: EditableDraft): string | null {
    if (!(d.amount > 0)) return t('Amount must be more than 0.');
    if (!d.occurred_on) return t('Pick a date.');
    if (d.kind === 'transfer') {
      if (!d.account_id || !d.to_account_id) return t('Pick both accounts.');
      if (d.account_id === d.to_account_id) return t('From and to accounts must differ.');
      return null;
    }
    if (d.kind === 'iou') {
      return d.person_name.trim() ? null : t('Who is it with?');
    }
    return d.account_id ? null : t('Pick an account.');
  }

  canConfirm(): boolean {
    const pending = this.drafts().filter((d) => !d.saved);
    return pending.length > 0 && pending.every((d) => this.validationError(d) === null);
  }

  async confirmAll(): Promise<void> {
    if (this.preview()) return void this.sampleLock.explain();
    if (this.submitting() || !this.canConfirm()) return;
    this.submitting.set(true);
    this.error.set(null);
    const people = new Map<string, string>();
    try {
      for (const draft of this.drafts()) {
        if (draft.saved) continue;
        draft.error = null;
        try {
          await this.saveDraft(draft, people);
          draft.saved = true;
        } catch (err: unknown) {
          const e = err as { status?: number; error?: { detail?: unknown } };
          if (isSampleLock(e)) {
            this.preview.set(true);
            return;
          }
          draft.error = apiErrorMessage(e, t('Could not save this item.'));
          this.error.set(t('Some items were not saved. Fix them and confirm again.'));
          return;
        }
      }
      void this.router.navigateByUrl('/home');
    } finally {
      this.submitting.set(false);
      this.drafts.update((list) => [...list]);
    }
  }

  private async personId(ref: { person_id: string | null; name: string }, cache: Map<string, string>): Promise<string> {
    if (ref.person_id) return ref.person_id;
    const key = ref.name.trim().toLowerCase();
    const cached = cache.get(key);
    if (cached) return cached;
    const created = await firstValueFrom(this.ledger.createPerson({ display_name: ref.name.trim() }));
    cache.set(key, created.id);
    return created.id;
  }

  private async saveDraft(d: EditableDraft, people: Map<string, string>): Promise<void> {
    const merchant = d.merchant.trim() || null;
    const note = d.note.trim() || null;
    // Kept on the draft, so pressing save again after a lost reply does not add it twice.
    d.client_key ??= crypto.randomUUID();

    if (d.kind === 'transfer') {
      await firstValueFrom(
        this.ledger.createTransfer({
          client_key: d.client_key,
          from_account_id: d.account_id,
          to_account_id: d.to_account_id,
          amount: d.amount,
          occurred_on: d.occurred_on,
          note,
        }),
      );
      return;
    }

    if (d.kind === 'iou') {
      const id = await this.personId({ person_id: d.person_id, name: d.person_name }, people);
      d.person_id = id;
      await firstValueFrom(
        this.ledger.createIou({ person_id: id, direction: d.iou_direction, amount: d.amount, note: note ?? merchant }),
      );
      return;
    }

    if (d.kind === 'expense' && d.split_with.length) {
      const ids: string[] = [];
      for (const ref of d.split_with) {
        const id = await this.personId(ref, people);
        ref.person_id = id;
        ids.push(id);
      }
      await firstValueFrom(
        this.ledger.createRichExpense({
          client_key: d.client_key,
          account_id: d.account_id,
          category_id: d.category_id || null,
          amount: d.amount,
          occurred_on: d.occurred_on,
          merchant,
          note,
          split_mode: 'equal',
          payer_person_ids: [],
          splits: [{ person_id: null, is_payer: false }, ...ids.map((id) => ({ person_id: id, is_payer: false }))],
        }),
      );
    } else {
      await firstValueFrom(
        this.ledger.createTransaction({
          client_key: d.client_key,
          txn_type: d.kind === 'income' ? 'income' : 'expense',
          account_id: d.account_id,
          category_id: d.category_id || null,
          amount: d.amount,
          occurred_on: d.occurred_on,
          merchant,
          note,
        }),
      );
    }

    if (merchant && (d.category_id || d.account_id)) {
      await firstValueFrom(
        this.ledger
          .learnMerchant({ merchant, category_id: d.category_id || null, account_id: d.account_id || null })
          .pipe(catchError(() => of(null))),
      );
    }
  }

  ask(question?: string): void {
    const q = (question ?? this.question).trim();
    if (!this.ai.reachable() || q.length < 3 || this.asking()) return;
    this.question = q;
    this.asking.set(true);
    this.askError.set(null);
    this.ledger.askLedger(q).subscribe({
      next: (res) => {
        this.asking.set(false);
        this.askResult.set(res);
      },
      error: (err) => {
        this.asking.set(false);
        this.askResult.set(null);
        this.askError.set(apiErrorMessage(err, t('Could not answer that.')));
      },
    });
  }

  toNumber(value: string | number | null): number {
    return value == null ? 0 : Number(value);
  }
}
