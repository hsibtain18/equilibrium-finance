import { Component, OnInit, computed, inject, signal, WritableSignal } from '@angular/core';
import { FormBuilder, ReactiveFormsModule, Validators } from '@angular/forms';
import { RouterLink } from '@angular/router';
import { ActionSheetController } from '@ionic/angular/standalone';

import { BudgetPublic, CategoryPublic, SavingsPublic } from '../../core/api/ledger.models';
import { LedgerService } from '../../core/api/ledger.service';
import { apiErrorMessage } from '../../core/api/api-status.service';
import { ConfirmService } from '../../shared/confirm/confirm.service';
import { SampleBannerComponent, isSampleLock } from '../../shared/sample-banner/sample-banner.component';
import { CurrencyService } from '../../core/currency/currency.service';
import { MoneyPipe } from '../../shared/money/money.pipe';
import { MoneyInputDirective } from '../../shared/money/money-input.directive';
import { dateLocale, t } from '../../core/i18n/t';
import { TPipe } from '../../core/i18n/t.pipe';
import { SampleLockService } from '../../core/onboarding/sample-lock.service';
import { PlanService } from '../../core/plan/plan.service';
import { PlanHintComponent } from '../../shared/plan-hint/plan-hint.component';

const CATEGORY_ICONS: [RegExp, string][] = [
  [/food|dining|restaurant|cafe/i, 'restaurant'],
  [/grocer/i, 'shopping_basket'],
  [/transport|commute|fuel|ride/i, 'directions_car'],
  [/util|electric|bill|internet/i, 'bolt'],
  [/rent|home/i, 'home'],
  [/health|medic/i, 'medical_services'],
  [/shop|cloth/i, 'shopping_bag'],
  [/entertain|tech|subscri/i, 'devices'],
  [/travel|trip/i, 'luggage'],
];

@Component({
  selector: 'app-budgets',
  standalone: true,
  imports: [TPipe, MoneyInputDirective, MoneyPipe, ReactiveFormsModule, RouterLink, SampleBannerComponent, PlanHintComponent],
  templateUrl: './budgets.component.html',
  styleUrl: './budgets.component.scss',
})
export class BudgetsComponent implements OnInit {
  private readonly sampleLock = inject(SampleLockService);
  protected readonly cur = inject(CurrencyService);
  private readonly fb = inject(FormBuilder);
  private readonly ledger = inject(LedgerService);
  private readonly confirm = inject(ConfirmService);
  private readonly plan = inject(PlanService);
  private readonly sheets = inject(ActionSheetController);

  readonly Math = Math;
  readonly budgets = signal<BudgetPublic[]>([]);
  readonly savings = signal<SavingsPublic[]>([]);
  readonly categories = signal<CategoryPublic[]>([]);
  readonly error = signal<string | null>(null);
  readonly loading = signal(true);
  readonly showBudgetForm = signal(false);
  readonly showGoalForm = signal(false);
  readonly preview = signal(false);

  private readonly now = new Date();
  readonly monthLabel = this.now.toLocaleDateString(dateLocale(), { month: 'long', year: 'numeric' });
  private readonly daysInMonth = new Date(this.now.getFullYear(), this.now.getMonth() + 1, 0).getDate();
  readonly daysLeft = this.daysInMonth - this.now.getDate() + 1;

  readonly totals = computed(() => {
    const list = this.budgets();
    const limit = list.reduce((s, b) => s + Number(b.limit_amount), 0);
    const spent = list.reduce((s, b) => s + Number(b.spent_amount), 0);
    const left = limit - spent;
    const pct = limit > 0 ? Math.round((spent / limit) * 100) : 0;
    const elapsed = Math.max(1, this.now.getDate());
    return {
      limit,
      spent,
      left,
      pct,
      dailyAllowed: Math.max(0, left) / Math.max(1, this.daysLeft),
      avgBurn: spent / elapsed,
    };
  });

  readonly budgetForm = this.fb.nonNullable.group({
    category_id: ['', Validators.required],
    limit_amount: [null as number | null, [Validators.required, Validators.min(1)]],
    year: [this.now.getFullYear(), Validators.required],
    month: [this.now.getMonth() + 1, Validators.required],
  });

  readonly savingsForm = this.fb.nonNullable.group({
    name: ['', Validators.required],
    target_amount: [null as number | null, [Validators.required, Validators.min(1)]],
    current_amount: [null as number | null, Validators.min(0)],
  });

  ngOnInit(): void {
    this.ledger.getOnboardingStatus().subscribe({
      next: (ob) => this.preview.set(ob.sample_data_active),
    });
    this.ledger.listCategories('expense').subscribe((c) => {
      this.categories.set(c);
      if (c.length) this.budgetForm.patchValue({ category_id: c[0].id });
    });
    this.reload();
  }

  reload(): void {
    this.plan.load();
    this.ledger.listBudgets().subscribe({
      next: (b) => {
        this.budgets.set(b);
        this.loading.set(false);
      },
      error: () => this.loading.set(false),
    });
    this.ledger.listSavings().subscribe((s) => this.savings.set(s));
  }

  saveBudget(): void {
    if (this.preview()) return void this.sampleLock.explain();
    if (this.budgetForm.invalid) return;
    const v = this.budgetForm.getRawValue();
    this.ledger.createBudget({ ...v, limit_amount: v.limit_amount ?? 0 }).subscribe({
      next: () => {
        this.showBudgetForm.set(false);
        this.reload();
      },
      error: (err) => this.fail(err, t('Budget failed')),
    });
  }

  saveSavings(): void {
    if (this.preview()) return void this.sampleLock.explain();
    if (this.savingsForm.invalid) return;
    const v = this.savingsForm.getRawValue();
    this.ledger.createSavings({ ...v, target_amount: v.target_amount ?? 0, current_amount: v.current_amount ?? 0 }).subscribe({
      next: () => {
        this.savingsForm.reset({ name: '', target_amount: null, current_amount: null });
        this.showGoalForm.set(false);
        this.reload();
      },
      error: (err) => this.fail(err, t('Savings failed')),
    });
  }

  async contribute(id: string): Promise<void> {
    if (this.preview()) return void this.sampleLock.explain();
    const amount = await this.confirm.askText({
      header: t('Add to savings'),
      placeholder: t('Amount in {0}', this.cur.symbol()),
      type: 'number',
      confirmText: t('Add'),
    });
    if (!amount || Number(amount) <= 0) return;
    this.ledger.contributeSavings(id, amount).subscribe({
      next: () => this.reload(),
      error: (err) => this.fail(err, t('Contribute failed')),
    });
  }

  /** Edit / withdraw / delete live behind one tap so the goal row stays uncluttered on a phone. */
  async manage(goal: SavingsPublic): Promise<void> {
    if (this.preview()) return void this.sampleLock.explain();
    const sheet = await this.sheets.create({
      header: goal.name,
      cssClass: 'eq-sheet',
      buttons: [
        { text: t('Edit name & target'), data: 'edit' },
        { text: t('Take money out'), data: 'withdraw' },
        { text: t('Delete goal'), role: 'destructive', data: 'delete' },
        { text: t('Cancel'), role: 'cancel' },
      ],
    });
    await sheet.present();
    const { data } = await sheet.onDidDismiss();
    if (data === 'edit') await this.editGoal(goal);
    else if (data === 'withdraw') await this.withdraw(goal);
    else if (data === 'delete') await this.deleteGoal(goal);
  }

  private async editGoal(goal: SavingsPublic): Promise<void> {
    const name = await this.confirm.askText({ header: t('Goal name'), value: goal.name, confirmText: t('Next') });
    if (!name?.trim()) return;
    const target = await this.confirm.askText({
      header: t('Target amount'),
      value: String(Number(goal.target_amount)),
      type: 'number',
      confirmText: t('Save'),
    });
    if (!target || Number(target) <= 0) return;
    this.ledger.updateSavings(goal.id, { name: name.trim(), target_amount: target }).subscribe({
      next: () => this.reload(),
      error: (err) => this.fail(err, t('Could not update goal')),
    });
  }

  private async withdraw(goal: SavingsPublic): Promise<void> {
    const amount = await this.confirm.askText({
      header: t('Take money out'),
      placeholder: t('Amount in {0}', this.cur.symbol()),
      type: 'number',
      confirmText: t('Withdraw'),
    });
    if (!amount || Number(amount) <= 0) return;
    this.ledger.withdrawSavings(goal.id, amount).subscribe({
      next: () => this.reload(),
      error: (err) => this.fail(err, t('Could not withdraw')),
    });
  }

  private async deleteGoal(goal: SavingsPublic): Promise<void> {
    const ok = await this.confirm.ask({
      header: t('Delete "{0}"?', goal.name),
      message: t('The goal is removed. Your accounts are not affected.'),
      confirmText: t('Delete'),
      destructive: true,
    });
    if (!ok) return;
    this.ledger.deleteSavings(goal.id).subscribe({
      next: () => this.reload(),
      error: (err) => this.fail(err, t('Could not delete goal')),
    });
  }

  private fail(err: { status?: number; error?: { detail?: string } }, fallback: string): void {
    if (isSampleLock(err)) this.preview.set(true);
    this.error.set(apiErrorMessage(err, fallback));
  }

  async manageBudget(budget: BudgetPublic): Promise<void> {
    if (this.preview()) return void this.sampleLock.explain();
    const name = t(budget.category_name ?? 'Budget');
    const action = await this.sheets.create({
      header: name,
      cssClass: 'eq-sheet',
      buttons: [
        { text: t('Change limit'), data: 'edit' },
        { text: t('Remove budget'), role: 'destructive', data: 'delete' },
        { text: t('Cancel'), role: 'cancel' },
      ],
    });
    await action.present();
    const { data } = await action.onDidDismiss();
    if (data === 'edit') {
      const limit = await this.confirm.askText({
        header: t('{0} limit', name),
        value: String(Number(budget.limit_amount)),
        type: 'number',
      });
      if (!limit || Number(limit) <= 0) return;
      this.ledger.updateBudget(budget.id, { limit_amount: limit }).subscribe({
        next: () => this.reload(),
        error: (err) => this.fail(err, t('Could not change the limit')),
      });
    } else if (data === 'delete') {
      const ok = await this.confirm.ask({
        header: t('Remove the {0} budget?', name),
        message: t('Your expenses are not affected.'),
        confirmText: t('Remove'),
        destructive: true,
      });
      if (!ok) return;
      this.ledger.deleteBudget(budget.id).subscribe({
        next: () => this.reload(),
        error: (err) => this.fail(err, t('Could not remove the budget')),
      });
    }
  }

  status(b: BudgetPublic): 'ok' | 'near' | 'over' {
    if (b.progress_pct > 100) return 'over';
    if (b.progress_pct >= 80) return 'near';
    return 'ok';
  }

  remaining(b: BudgetPublic): number {
    return Number(b.limit_amount) - Number(b.spent_amount);
  }

  iconFor(name: string | null): string {
    return CATEGORY_ICONS.find(([re]) => re.test(name ?? ''))?.[1] ?? 'category';
  }

  openBudgetForm(): void {
    if (this.preview()) return void this.sampleLock.explain();
    this.showBudgetForm.set(true);
  }

  /** Opens or closes a form. On sample data it says why nothing can be added, before anything is typed. */
  async toggleForm(form: WritableSignal<boolean>): Promise<void> {
    if (!form()) {
      if (this.preview()) return this.sampleLock.explain().then(() => undefined);
      // The budget form also changes existing limits, so only a new goal is stopped here.
      const goals = this.savings().length;
      if (form === this.showGoalForm && this.plan.full('goals', goals) && !(await this.plan.allows('goals', goals))) return;
    }
    form.update((open) => !open);
  }
}
