import { Component, OnInit, inject, signal } from '@angular/core';
import { FormBuilder, ReactiveFormsModule, Validators } from '@angular/forms';
import { Router, RouterLink } from '@angular/router';

import { AccountPublic, CategoryPublic, GroupPublic, PersonPublic } from '../../../core/api/ledger.models';
import { LedgerService } from '../../../core/api/ledger.service';

@Component({
  selector: 'app-expense-create',
  standalone: true,
  imports: [ReactiveFormsModule, RouterLink],
  templateUrl: './expense-create.component.html',
  styleUrl: './expense-create.component.scss',
})
export class ExpenseCreateComponent implements OnInit {
  private readonly fb = inject(FormBuilder);
  private readonly ledger = inject(LedgerService);
  private readonly router = inject(Router);

  readonly accounts = signal<AccountPublic[]>([]);
  readonly categories = signal<CategoryPublic[]>([]);
  readonly people = signal<PersonPublic[]>([]);
  readonly groups = signal<GroupPublic[]>([]);
  readonly splitWith = signal<string[]>([]);
  readonly submitting = signal(false);
  readonly error = signal<string | null>(null);

  readonly form = this.fb.nonNullable.group({
    account_id: ['', Validators.required],
    category_id: [''],
    group_id: [''],
    amount: [0, [Validators.required, Validators.min(0.01)]],
    occurred_on: [new Date().toISOString().slice(0, 10), Validators.required],
    merchant: [''],
    note: [''],
    tags: [''],
    receipt_url: [''],
  });

  ngOnInit(): void {
    this.ledger.listAccounts().subscribe({
      next: (accounts) => {
        this.accounts.set(accounts);
        if (accounts.length && !this.form.controls.account_id.value) {
          this.form.controls.account_id.setValue(accounts[0].id);
        }
      },
    });
    this.ledger.listCategories('expense').subscribe({
      next: (categories) => this.categories.set(categories),
    });
    this.ledger.listPeople().subscribe((p) => this.people.set(p));
    this.ledger.listGroups().subscribe((g) => this.groups.set(g));
  }

  toggleSplit(id: string, checked: boolean): void {
    this.splitWith.update((ids) =>
      checked ? Array.from(new Set([...ids, id])) : ids.filter((x) => x !== id),
    );
  }

  submit(): void {
    if (this.form.invalid || this.submitting()) {
      this.form.markAllAsTouched();
      return;
    }
    this.submitting.set(true);
    this.error.set(null);
    const value = this.form.getRawValue();
    const amount = Number(value.amount);
    const others = this.splitWith();
    const parts = others.length + 1;
    const share = Math.round((amount / parts) * 100) / 100;
    const splits =
      others.length === 0
        ? []
        : [
            { user_id: null, person_id: null, amount: share },
            ...others.map((person_id) => ({ person_id, amount: share })),
          ];
    // Fix rounding remainder on first (self) share
    if (splits.length) {
      const assigned = splits.reduce((sum, s) => sum + Number(s.amount), 0);
      splits[0].amount = Math.round((amount - (assigned - Number(splits[0].amount))) * 100) / 100;
    }

    this.ledger
      .createRichExpense({
        account_id: value.account_id,
        category_id: value.category_id || null,
        group_id: value.group_id || null,
        amount,
        occurred_on: value.occurred_on,
        merchant: value.merchant || null,
        note: value.note || null,
        tags: value.tags || null,
        receipt_url: value.receipt_url || null,
        splits,
      })
      .subscribe({
        next: () => {
          this.submitting.set(false);
          void this.router.navigateByUrl('/home');
        },
        error: (err) => {
          this.submitting.set(false);
          this.error.set(err?.error?.detail ?? 'Could not save expense.');
        },
      });
  }
}
