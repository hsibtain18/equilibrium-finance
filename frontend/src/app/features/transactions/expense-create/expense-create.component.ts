import { CurrencyPipe } from '@angular/common';
import { Component, OnInit, computed, inject, signal } from '@angular/core';
import { toSignal } from '@angular/core/rxjs-interop';
import { FormBuilder, ReactiveFormsModule, Validators } from '@angular/forms';
import { ActivatedRoute, Router, RouterLink } from '@angular/router';

import { MerchantSuggestionsComponent } from '../../../shared/merchant-suggestions/merchant-suggestions.component';
import { SampleBannerComponent, isSampleLock } from '../../../shared/sample-banner/sample-banner.component';
import { SmartMatchComponent } from '../../../shared/smart-match/smart-match.component';

import {
  AccountPublic,
  CategoryPublic,
  GroupPublic,
  MerchantSuggestion,
  PersonPublic,
} from '../../../core/api/ledger.models';
import { LedgerService } from '../../../core/api/ledger.service';

type SplitMode = 'equal' | 'exact' | 'percent' | 'shares';

@Component({
  selector: 'app-expense-create',
  standalone: true,
  imports: [
    CurrencyPipe,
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
  private readonly fb = inject(FormBuilder);
  private readonly ledger = inject(LedgerService);
  private readonly router = inject(Router);
  private readonly route = inject(ActivatedRoute);

  readonly accounts = signal<AccountPublic[]>([]);
  readonly categories = signal<CategoryPublic[]>([]);
  readonly people = signal<PersonPublic[]>([]);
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
    amount: [0, [Validators.required, Validators.min(0.01)]],
    occurred_on: [new Date().toISOString().slice(0, 10), Validators.required],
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

  ngOnInit(): void {
    this.ledger.getOnboardingStatus().subscribe({
      next: (ob) => {
        this.preview.set(ob.sample_data_active);
        this.loadFormData();
      },
      error: () => {
        // Fail closed: unknown sample-lock status → send home instead of inviting writes.
        this.error.set('Could not verify ledger status. Try again from Home.');
        void this.router.navigateByUrl('/home');
      },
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
    });
    this.ledger.listCategories('expense').subscribe({
      next: (categories) => {
        this.categories.set(categories);
        const wanted = query.get('category');
        if (wanted && categories.some((c) => c.id === wanted)) this.form.patchValue({ category_id: wanted });
      },
    });
    this.ledger.listPeople().subscribe((p) => this.people.set(p));
    this.ledger.listGroups().subscribe((g) => {
      this.groups.set(g);
      const groupId = this.route.snapshot.queryParamMap.get('group');
      if (groupId && g.some((x) => x.id === groupId)) this.form.patchValue({ group_id: groupId });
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
    if (this.preview()) return;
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
              this.error.set(err?.error?.detail ?? 'Expense saved, but receipt upload failed.');
            },
          });
        },
        error: (err) => {
          this.submitting.set(false);
          const detail = err?.error?.detail ?? 'Could not save expense.';
          if (isSampleLock(err)) {
            this.preview.set(true);
            return;
          }
          this.error.set(detail);
        },
      });
  }
}
