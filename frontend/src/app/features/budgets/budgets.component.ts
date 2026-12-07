import { CurrencyPipe } from '@angular/common';
import { Component, OnInit, inject, signal } from '@angular/core';
import { FormBuilder, ReactiveFormsModule, Validators } from '@angular/forms';
import { RouterLink } from '@angular/router';

import { BudgetPublic, CategoryPublic, SavingsPublic } from '../../core/api/ledger.models';
import { LedgerService } from '../../core/api/ledger.service';

@Component({
  selector: 'app-budgets',
  standalone: true,
  imports: [CurrencyPipe, ReactiveFormsModule, RouterLink],
  templateUrl: './budgets.component.html',
  styleUrl: './budgets.component.scss',
})
export class BudgetsComponent implements OnInit {
  private readonly fb = inject(FormBuilder);
  private readonly ledger = inject(LedgerService);

  readonly Math = Math;
  readonly budgets = signal<BudgetPublic[]>([]);
  readonly savings = signal<SavingsPublic[]>([]);
  readonly categories = signal<CategoryPublic[]>([]);
  readonly error = signal<string | null>(null);

  private readonly now = new Date();

  readonly budgetForm = this.fb.nonNullable.group({
    category_id: ['', Validators.required],
    limit_amount: [10000, [Validators.required, Validators.min(1)]],
    year: [this.now.getFullYear(), Validators.required],
    month: [this.now.getMonth() + 1, Validators.required],
  });

  readonly savingsForm = this.fb.nonNullable.group({
    name: ['', Validators.required],
    target_amount: [100000, [Validators.required, Validators.min(1)]],
    current_amount: [0, Validators.min(0)],
  });

  ngOnInit(): void {
    this.ledger.listCategories('expense').subscribe((c) => {
      this.categories.set(c);
      if (c.length) this.budgetForm.patchValue({ category_id: c[0].id });
    });
    this.reload();
  }

  reload(): void {
    this.ledger.listBudgets().subscribe((b) => this.budgets.set(b));
    this.ledger.listSavings().subscribe((s) => this.savings.set(s));
  }

  saveBudget(): void {
    if (this.budgetForm.invalid) return;
    const v = this.budgetForm.getRawValue();
    this.ledger.createBudget(v).subscribe({
      next: () => this.reload(),
      error: (err) => this.error.set(err?.error?.detail ?? 'Budget failed'),
    });
  }

  saveSavings(): void {
    if (this.savingsForm.invalid) return;
    const v = this.savingsForm.getRawValue();
    this.ledger.createSavings(v).subscribe({
      next: () => {
        this.savingsForm.reset({ name: '', target_amount: 100000, current_amount: 0 });
        this.reload();
      },
      error: (err) => this.error.set(err?.error?.detail ?? 'Savings failed'),
    });
  }

  contribute(id: string): void {
    const amount = prompt('Contribute amount (PKR)');
    if (!amount) return;
    this.ledger.contributeSavings(id, amount).subscribe({
      next: () => this.reload(),
      error: (err) => this.error.set(err?.error?.detail ?? 'Contribute failed'),
    });
  }
}
