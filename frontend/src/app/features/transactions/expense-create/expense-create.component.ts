import { Component, OnInit, inject, signal } from '@angular/core';
import { FormBuilder, ReactiveFormsModule, Validators } from '@angular/forms';
import { Router, RouterLink } from '@angular/router';

import { AccountPublic, CategoryPublic, GroupPublic, PersonPublic } from '../../../core/api/ledger.models';
import { LedgerService } from '../../../core/api/ledger.service';

type SplitMode = 'equal' | 'exact' | 'percent' | 'shares';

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
  readonly coPayers = signal<string[]>([]);
  readonly splitMode = signal<SplitMode>('equal');
  readonly submitting = signal(false);
  readonly error = signal<string | null>(null);
  readonly receiptFile = signal<File | null>(null);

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

  setMode(mode: SplitMode): void {
    this.splitMode.set(mode);
  }

  toggleSplit(id: string, checked: boolean): void {
    this.splitWith.update((ids) =>
      checked ? Array.from(new Set([...ids, id])) : ids.filter((x) => x !== id),
    );
    if (!checked) {
      this.coPayers.update((ids) => ids.filter((x) => x !== id));
    }
  }

  togglePayer(id: string, checked: boolean): void {
    this.coPayers.update((ids) =>
      checked ? Array.from(new Set([...ids, id])) : ids.filter((x) => x !== id),
    );
  }

  onReceiptPicked(event: Event): void {
    const input = event.target as HTMLInputElement;
    this.receiptFile.set(input.files?.[0] ?? null);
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
    const mode = this.splitMode();
    const coPayers = this.coPayers();

    let splits: {
      person_id?: string | null;
      user_id?: string | null;
      amount?: number;
      percent?: number;
      shares?: number;
      is_payer?: boolean;
    }[] = [];

    if (others.length) {
      const participants = [null, ...others] as (string | null)[];
      if (mode === 'equal') {
        splits = participants.map((person_id) => ({
          person_id,
          shares: 1,
          is_payer: person_id ? coPayers.includes(person_id) : false,
        }));
      } else if (mode === 'shares') {
        splits = participants.map((person_id) => ({
          person_id,
          shares: person_id ? 1 : 1,
          is_payer: person_id ? coPayers.includes(person_id) : false,
        }));
      } else if (mode === 'percent') {
        const each = Math.floor((100 / participants.length) * 100) / 100;
        let used = 0;
        splits = participants.map((person_id, idx) => {
          const percent = idx === participants.length - 1 ? Math.round((100 - used) * 100) / 100 : each;
          used += percent;
          return {
            person_id,
            percent,
            is_payer: person_id ? coPayers.includes(person_id) : false,
          };
        });
      } else {
        const each = Math.round((amount / participants.length) * 100) / 100;
        let used = 0;
        splits = participants.map((person_id, idx) => {
          const lineAmount =
            idx === participants.length - 1 ? Math.round((amount - used) * 100) / 100 : each;
          used += lineAmount;
          return {
            person_id,
            amount: lineAmount,
            is_payer: person_id ? coPayers.includes(person_id) : false,
          };
        });
      }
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
        split_mode: others.length ? mode : 'exact',
        payer_person_ids: coPayers,
        splits,
      })
      .subscribe({
        next: (txn) => {
          const file = this.receiptFile();
          const goHome = () => {
            this.ledger.getOnboardingStatus().subscribe({
              next: (ob) => {
                this.submitting.set(false);
                void this.router.navigateByUrl(ob.sample_data_active ? '/home?clearSample=1' : '/home');
              },
              error: () => {
                this.submitting.set(false);
                void this.router.navigateByUrl('/home');
              },
            });
          };
          if (!file) {
            goHome();
            return;
          }
          this.ledger.uploadReceipt(txn.id, file).subscribe({
            next: () => {
              this.ledger.getOnboardingStatus().subscribe({
                next: (ob) => {
                  this.submitting.set(false);
                  const q = ob.sample_data_active ? '?clearSample=1' : '';
                  void this.router.navigateByUrl(ob.sample_data_active ? `/home${q}` : `/transactions/${txn.id}`);
                },
                error: () => {
                  this.submitting.set(false);
                  void this.router.navigateByUrl(`/transactions/${txn.id}`);
                },
              });
            },
            error: (err) => {
              this.submitting.set(false);
              this.error.set(err?.error?.detail ?? 'Expense saved, but receipt upload failed.');
            },
          });
        },
        error: (err) => {
          this.submitting.set(false);
          this.error.set(err?.error?.detail ?? 'Could not save expense.');
        },
      });
  }
}
