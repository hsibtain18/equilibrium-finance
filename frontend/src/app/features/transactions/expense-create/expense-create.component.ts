import { Component, OnInit, computed, inject, signal } from '@angular/core';
import { FEATURES } from '../../../core/features';
import { toSignal } from '@angular/core/rxjs-interop';
import { FormBuilder, ReactiveFormsModule, Validators } from '@angular/forms';
import { ActivatedRoute, Router, RouterLink } from '@angular/router';

import { forkJoin } from 'rxjs';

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
  TransactionPublic,
} from '../../../core/api/ledger.models';
import { LedgerService, RichExpensePayload } from '../../../core/api/ledger.service';
import { apiErrorMessage } from '../../../core/api/api-status.service';
import { CurrencyService } from '../../../core/currency/currency.service';
import { MoneyInputDirective } from '../../../shared/money/money-input.directive';
import { ToastService } from '../../../shared/toast/toast.service';
import { localToday } from '../../../shared/date/local-date';
import { ExpenseSplit } from './expense-split';
import { SplitCardComponent } from './split-card/split-card.component';
import { t } from '../../../core/i18n/t';
import { TPipe } from '../../../core/i18n/t.pipe';
import { SampleLockService } from '../../../core/onboarding/sample-lock.service';

@Component({
  selector: 'app-expense-create',
  standalone: true,
  imports: [
    TPipe,
    SkeletonComponent,
    MoneyInputDirective,
    ReactiveFormsModule,
    RouterLink,
    SampleBannerComponent,
    MerchantSuggestionsComponent,
    SplitCardComponent,
    SmartMatchComponent,
  ],
  providers: [ExpenseSplit],
  templateUrl: './expense-create.component.html',
  styleUrl: './expense-create.component.scss',
})
export class ExpenseCreateComponent implements OnInit {
  private readonly sampleLock = inject(SampleLockService);
  readonly receiptUpload = FEATURES.receiptUpload;
  private readonly soonToast = inject(ToastService);
  protected readonly cur = inject(CurrencyService);
  readonly split = inject(ExpenseSplit);
  private readonly fb = inject(FormBuilder);
  private readonly ledger = inject(LedgerService);
  private readonly router = inject(Router);
  private readonly route = inject(ActivatedRoute);
  readonly ai = inject(AiAvailabilityService);
  private readonly offline = inject(OfflineSyncService);
  private readonly toast = inject(ToastService);

  /** Set when the form was opened to change a saved expense. */
  readonly editId = this.route.snapshot.paramMap.get('id');
  /** The expense being changed; the form stays hidden until it has loaded. */
  readonly original = signal<TransactionPublic | null>(null);
  readonly hasUploadedReceipt = computed(() => !!this.original()?.receipt_url?.startsWith('/api/'));

  readonly accounts = signal<AccountPublic[]>([]);
  readonly categories = signal<CategoryPublic[]>([]);
  readonly groups = signal<GroupPublic[]>([]);
  readonly submitting = signal(false);
  readonly preview = signal(false);
  readonly error = signal<string | null>(null);
  readonly receiptFile = signal<File | null>(null);

  readonly form = this.fb.nonNullable.group({
    account_id: ['', Validators.required],
    category_id: [''],
    group_id: [''],
    amount: this.split.total,
    occurred_on: [localToday(), Validators.required],
    merchant: [''],
    note: [''],
    tags: [''],
    receipt_url: [''],
  });

  readonly categoryId = toSignal(this.form.controls.category_id.valueChanges, { initialValue: '' });
  readonly accountId = toSignal(this.form.controls.account_id.valueChanges, { initialValue: '' });
  readonly merchant = toSignal(this.form.controls.merchant.valueChanges, { initialValue: '' });
  readonly merchantFocused = signal(false);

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
        this.error.set(t('Could not verify ledger status. Try again from Home.'));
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
        this.split.fill(lines);
        this.original.set(txn);
      },
      error: (err) => this.error.set(apiErrorMessage(err, t('Could not load this expense.'))),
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
      error: (err) => this.error.set(apiErrorMessage(err, t('Could not load your accounts.'))),
    });
    this.ledger.listCategories('expense').subscribe({
      next: (categories) => {
        this.categories.set(categories);
        const wanted = query.get('category');
        if (wanted && categories.some((c) => c.id === wanted)) this.form.patchValue({ category_id: wanted });
      },
    });
    this.split.loadPeople();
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

  onReceiptPicked(event: Event): void {
    const input = event.target as HTMLInputElement;
    this.receiptFile.set(input.files?.[0] ?? null);
  }

  submit(): void {
    if (this.preview()) return void this.sampleLock.explain();
    if (this.form.invalid || this.submitting()) {
      this.form.markAllAsTouched();
      return;
    }
    if (this.split.keys().length && this.split.unsettled() !== 0) {
      this.error.set(t('The split does not add up to the total yet. Settle the remaining amount first.'));
      return;
    }
    if (this.split.keys().length && !Object.values(this.split.values()).some((v) => v > 0)) {
      this.error.set(t('Give at least one person a share of the bill.'));
      return;
    }
    this.submitting.set(true);
    this.error.set(null);
    const value = this.form.getRawValue();
    const amount = Number(value.amount);
    const splits = this.split.payload();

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
      split_mode: splits.length ? this.split.splitMode() : 'exact',
      payer_person_ids: this.split.coPayers(),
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
              this.error.set(apiErrorMessage(err, t('Expense saved, but receipt upload failed.')));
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
          const detail = apiErrorMessage(err, t('Could not save expense.'));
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
      this.toast.show(t('Expense updated.'));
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
        ...(splits.length || this.split.saved().length ? { split_mode: body.split_mode, splits } : {}),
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
              this.error.set(apiErrorMessage(err, t('Changes saved, but receipt upload failed.')));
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
              ? t("You're offline. Changes to a saved expense need a connection.")
              : apiErrorMessage(err, t('Could not save your changes.')),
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
            ? t('Saved on this phone without the receipt. Add the photo after it syncs.')
            : t('Saved on this phone. It syncs when you are online.'),
        );
        void this.router.navigateByUrl('/transactions');
      },
      error: () => {
        this.submitting.set(false);
        this.error.set(t("You're offline and this couldn't be saved on the phone. Try again."));
      },
    });
  }

  receiptSoon(): void {
    this.soonToast.show(t('Receipt upload is coming soon.'), { kind: 'info' });
  }
}
