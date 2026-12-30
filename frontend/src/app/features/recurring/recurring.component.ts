import { DatePipe, TitleCasePipe } from '@angular/common';
import { Component, OnInit, inject, signal, WritableSignal } from '@angular/core';
import { FormBuilder, ReactiveFormsModule, Validators } from '@angular/forms';

import { AccountPublic, CategoryPublic, RecurringPublic } from '../../core/api/ledger.models';
import { LedgerService } from '../../core/api/ledger.service';
import { ConfirmService } from '../../shared/confirm/confirm.service';
import { SampleBannerComponent } from '../../shared/sample-banner/sample-banner.component';
import { apiErrorMessage } from '../../core/api/api-status.service';
import { CurrencyService } from '../../core/currency/currency.service';
import { MoneyPipe } from '../../shared/money/money.pipe';
import { MoneyInputDirective } from '../../shared/money/money-input.directive';
import { localToday } from '../../shared/date/local-date';
import { t } from '../../core/i18n/t';
import { TPipe } from '../../core/i18n/t.pipe';
import { SampleLockService } from '../../core/onboarding/sample-lock.service';
import { PlanService } from '../../core/plan/plan.service';
import { PlanHintComponent } from '../../shared/plan-hint/plan-hint.component';

@Component({
  selector: 'app-recurring',
  standalone: true,
  imports: [TPipe, MoneyInputDirective, MoneyPipe, DatePipe, ReactiveFormsModule, SampleBannerComponent, TitleCasePipe, PlanHintComponent],
  templateUrl: './recurring.component.html',
  styleUrl: './recurring.component.scss',
})
export class RecurringComponent implements OnInit {
  private readonly sampleLock = inject(SampleLockService);
  /** "Every month", "Every 2 weeks". */
  every(rule: { frequency: string; interval: number }): string {
    const one: Record<string, string> = { daily: t('day'), weekly: t('week'), monthly: t('month'), yearly: t('year') };
    const many: Record<string, string> = { daily: t('days'), weekly: t('weeks'), monthly: t('months'), yearly: t('years') };
    return rule.interval > 1 ? t('Every {0} {1}', rule.interval, many[rule.frequency]) : t('Every {0}', one[rule.frequency]);
  }

  protected readonly cur = inject(CurrencyService);
  private readonly fb = inject(FormBuilder);
  private readonly ledger = inject(LedgerService);
  private readonly confirm = inject(ConfirmService);
  private readonly plan = inject(PlanService);

  readonly rules = signal<RecurringPublic[]>([]);
  readonly accounts = signal<AccountPublic[]>([]);
  readonly categories = signal<CategoryPublic[]>([]);
  readonly error = signal<string | null>(null);
  readonly notice = signal<string | null>(null);
  readonly busy = signal(false);
  readonly showForm = signal(false);
  readonly preview = signal(false);

  readonly form = this.fb.nonNullable.group({
    account_id: ['', Validators.required],
    category_id: [''],
    txn_type: ['expense' as 'expense' | 'income', Validators.required],
    amount: [null as number | null, [Validators.required, Validators.min(1)]],
    merchant: [''],
    note: [''],
    frequency: ['monthly' as 'daily' | 'weekly' | 'monthly' | 'yearly', Validators.required],
    interval: [1, [Validators.required, Validators.min(1), Validators.max(24)]],
    start_on: [localToday(), Validators.required],
  });

  ngOnInit(): void {
    this.ledger.getOnboardingStatus().subscribe({
      next: (ob) => {
        this.preview.set(ob.sample_data_active);
      },
    });
    this.ledger.listAccounts().subscribe((a) => {
      this.accounts.set(a);
      if (a.length) this.form.patchValue({ account_id: a[0].id });
    });
    this.ledger.listCategories('expense').subscribe((c) => this.categories.set(c));
    this.reload();
  }

  reload(): void {
    this.plan.load();
    this.ledger.listRecurring().subscribe({
      next: (rows) => this.rules.set(rows),
      error: () => this.error.set(t('Could not load recurring rules.')),
    });
  }

  save(): void {
    if (this.preview()) return void this.sampleLock.explain();
    if (this.form.invalid) return;
    this.busy.set(true);
    this.error.set(null);
    const v = this.form.getRawValue();
    this.ledger
      .createRecurring({
        account_id: v.account_id,
        category_id: v.category_id || null,
        txn_type: v.txn_type,
        amount: v.amount ?? 0,
        merchant: v.merchant || null,
        note: v.note || null,
        frequency: v.frequency,
        interval: v.interval,
        start_on: v.start_on,
      })
      .subscribe({
        next: () => {
          this.busy.set(false);
          this.form.patchValue({ merchant: '', note: '', amount: null });
          this.showForm.set(false);
          this.reload();
        },
        error: (err) => {
          this.busy.set(false);
          this.error.set(apiErrorMessage(err, t('Could not create recurring rule.')));
        },
      });
  }

  /** Paused and finished rules don't use up the free plan's places. */
  running(): number {
    return this.rules().filter((r) => r.is_active).length;
  }

  toggleActive(rule: RecurringPublic): void {
    if (this.preview()) return void this.sampleLock.explain();
    this.ledger.updateRecurring(rule.id, { is_active: !rule.is_active }).subscribe({
      next: () => this.reload(),
      error: (err) => this.error.set(apiErrorMessage(err, t('Update failed'))),
    });
  }

  async remove(rule: RecurringPublic): Promise<void> {
    if (this.preview()) return void this.sampleLock.explain();
    const ok = await this.confirm.ask({
      header: t('Delete recurring?'),
      message: t('“{0}” will stop being logged.', rule.merchant || rule.note || rule.frequency),
      confirmText: t('Delete'),
      destructive: true,
    });
    if (!ok) return;
    this.ledger.deleteRecurring(rule.id).subscribe({
      next: () => this.reload(),
      error: (err) => this.error.set(apiErrorMessage(err, t('Delete failed'))),
    });
  }

  runDue(): void {
    if (this.preview()) return void this.sampleLock.explain();
    this.busy.set(true);
    this.notice.set(null);
    this.ledger.runDueRecurring().subscribe({
      next: (res) => {
        this.busy.set(false);
        this.notice.set(
          res.created
            ? t('Posted {0} due transaction{1}.', res.created, res.created === 1 ? '' : 's')
            : t('Nothing due right now.'),
        );
        this.reload();
      },
      error: (err) => {
        this.busy.set(false);
        this.error.set(apiErrorMessage(err, t('Run due failed')));
      },
    });
  }

  /** Opens or closes a form. On sample data it says why nothing can be added, before anything is typed. */
  async toggleForm(form: WritableSignal<boolean>): Promise<void> {
    if (!form()) {
      if (this.preview()) return this.sampleLock.explain().then(() => undefined);
      const running = this.running();
      if (this.plan.full('recurring', running) && !(await this.plan.allows('recurring', running))) return;
    }
    form.update((open) => !open);
  }
}
