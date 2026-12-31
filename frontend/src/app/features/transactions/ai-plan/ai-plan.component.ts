import { Component, OnInit, computed, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { Router } from '@angular/router';

import { apiErrorMessage } from '../../../core/api/api-status.service';
import {
  AccountPublic,
  AiQuota,
  PlanAction,
  PlanApplyResponse,
  PlanResponse,
  PlanStep,
  SampleQuery,
} from '../../../core/api/ledger.models';
import { LedgerService } from '../../../core/api/ledger.service';
import { CurrencyService } from '../../../core/currency/currency.service';
import { MoneyPipe } from '../../../shared/money/money.pipe';
import { t } from '../../../core/i18n/t';
import { TPipe } from '../../../core/i18n/t.pipe';
import { PlanService } from '../../../core/plan/plan.service';
import { PrivacyLinkComponent } from '../../../shared/privacy-link/privacy-link.component';

const ICONS: Record<string, string> = {
  create_account: 'account_balance',
  create_trip: 'luggage',
  add_transaction: 'receipt_long',
  add_transfer: 'swap_horiz',
  add_iou: 'handshake',
  add_recurring: 'event_repeat',
  query_transactions: 'search',
};

const LEVEL_LABEL: Record<SampleQuery['level'], string> = {
  simple: t('Simple'),
  nested: t('Several steps in one query'),
  question: t('Questions'),
};

/** One text becomes one plan of ordered steps. Preview first, nothing is saved until Apply. */
@Component({
  selector: 'app-ai-plan',
  standalone: true,
  imports: [PrivacyLinkComponent, TPipe, MoneyPipe, FormsModule],
  templateUrl: './ai-plan.component.html',
  styleUrl: './ai-plan.component.scss',
})
export class AiPlanComponent implements OnInit {
  protected readonly cur = inject(CurrencyService);

  get placeholderExample(): string {
    const i = this.cur.info();
    return `e.g. create a bank account called ${i.bank}, add dinner ${this.cur.format(5000 * i.scale)}, I paid, split with ${i.friend} and Sam`;
  }
  private readonly ledger = inject(LedgerService);
  private readonly router = inject(Router);
  private readonly limits = inject(PlanService);

  readonly quota = signal<AiQuota | null>(null);
  readonly samples = signal<SampleQuery[]>([]);
  readonly accounts = signal<AccountPublic[]>([]);
  readonly plan = signal<PlanResponse | null>(null);
  readonly applied = signal<PlanApplyResponse | null>(null);
  readonly sampleNote = signal<SampleQuery | null>(null);
  readonly running = signal(false);
  readonly applying = signal(false);
  readonly error = signal<string | null>(null);
  readonly showJson = signal(false);

  text = '';

  readonly blocked = computed(() => {
    const q = this.quota();
    return !!q && q.enforced && q.remaining <= 0;
  });

  readonly groups = computed(() => {
    const levels: SampleQuery['level'][] = ['simple', 'nested', 'question'];
    return levels
      .map((level) => ({ level, label: LEVEL_LABEL[level], items: this.samples().filter((s) => s.level === level) }))
      .filter((g) => g.items.length);
  });

  readonly json = computed(() => {
    const p = this.plan();
    return p ? JSON.stringify({ actions: p.actions, deferred: p.deferred }, null, 2) : '';
  });

  explainQuota(): void {
    void this.limits.explain(t('{0}.', this.quotaLabel()));
  }

  ngOnInit(): void {
    this.limits.load();
    this.refreshQuota();
    this.ledger.getAiSamples().subscribe({ next: (s) => this.samples.set(s), error: () => this.samples.set([]) });
    this.ledger.listAccounts().subscribe({ next: (a) => this.accounts.set(a), error: () => this.accounts.set([]) });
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
    return t('All {0} AI queries used. Next one {1}', q.limit, this.waitLabel(q.next_available_at));
  }

  waitLabel(iso: string | null): string {
    if (!iso) return 'soon';
    const minutes = Math.max(Math.ceil((new Date(iso).getTime() - Date.now()) / 60000), 1);
    const h = Math.floor(minutes / 60);
    const m = minutes % 60;
    if (h && m) return t('in {0} h {1} min', h, m);
    return h ? t('in {0} h', h) : t('in {0} min', m);
  }

  icon(type: string): string {
    return ICONS[type] ?? 'bolt';
  }

  useSample(sample: SampleQuery): void {
    this.text = sample.text;
    this.sampleNote.set(sample);
    this.reset(false);
  }

  useDeferred(text: string): void {
    this.text = text;
    this.sampleNote.set(null);
    this.reset(false);
  }

  reset(clearText = true): void {
    this.plan.set(null);
    this.applied.set(null);
    this.error.set(null);
    this.showJson.set(false);
    if (clearText) {
      this.text = '';
      this.sampleNote.set(null);
    }
  }

  run(): void {
    const text = this.text.trim();
    if (text.length < 3 || this.running()) return;
    if (this.blocked()) return this.explainQuota();
    this.running.set(true);
    this.error.set(null);
    this.applied.set(null);
    this.ledger.planText(text).subscribe({
      next: (res) => {
        this.running.set(false);
        this.plan.set(res);
        this.quota.set(res.quota);
        // The text is only needed to ask. Once a plan exists it is dropped.
        this.text = '';
      },
      error: (err) => {
        this.running.set(false);
        this.plan.set(null);
        this.error.set(apiErrorMessage(err, t('Could not read that.')));
        this.refreshQuota(); // an off-topic text still uses a query
      },
    });
  }

  /** Steps where the user can fix a missing/unknown account without asking the model again. */
  needsAccount(step: PlanStep): boolean {
    return (
      step.issues.some((i) => /account/i.test(i)) &&
      ['add_transaction', 'add_recurring'].includes(step.type)
    );
  }

  chooseAccount(step: PlanStep, accountId: string): void {
    const account = this.accounts().find((a) => a.id === accountId);
    const current = this.plan();
    if (!account || !current) return;
    const actions: PlanAction[] = current.actions.map((a, i) =>
      i === step.index - 1 ? { ...a, account: account.name, account_ref: undefined } : a,
    );
    this.ledger.previewPlan(actions).subscribe({
      next: (res) => this.plan.set({ ...res, quota: current.quota, deferred: current.deferred }),
      error: (err) => this.error.set(apiErrorMessage(err, t('Could not re-check the plan.'))),
    });
  }

  apply(): void {
    const current = this.plan();
    if (!current || !current.can_apply || this.applying()) return;
    this.applying.set(true);
    this.error.set(null);
    this.ledger.applyPlan(current.actions).subscribe({
      next: (res) => {
        this.applying.set(false);
        this.applied.set(res);
      },
      error: (err) => {
        this.applying.set(false);
        this.error.set(apiErrorMessage(err, t('Could not save the plan.')));
      },
    });
  }

  done(): void {
    void this.router.navigateByUrl('/home');
  }

  toNumber(value: string | number | null): number {
    return value == null ? 0 : Number(value);
  }
}
