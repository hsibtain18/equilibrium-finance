import { Component, ElementRef, OnInit, ViewChild, computed, inject, output, signal } from '@angular/core';
import { toSignal } from '@angular/core/rxjs-interop';
import { FormBuilder, ReactiveFormsModule, Validators } from '@angular/forms';
import { Router, RouterLink } from '@angular/router';
import { forkJoin } from 'rxjs';

import { AccountPublic, CategoryPublic, MerchantSuggestion, RecentExpense, TransactionPublic } from '../../core/api/ledger.models';
import { LedgerService } from '../../core/api/ledger.service';
import { MerchantSuggestionsComponent } from '../merchant-suggestions/merchant-suggestions.component';
import { isSampleLock } from '../sample-banner/sample-banner.component';
import { SmartMatchComponent } from '../smart-match/smart-match.component';
import { apiErrorMessage } from '../../core/api/api-status.service';
import { CurrencyService } from '../../core/currency/currency.service';
import { MoneyInputDirective } from '../money/money-input.directive';
import { OfflineSyncService } from '../../core/offline/offline-sync.service';
import { ToastService } from '../toast/toast.service';
import { localToday } from '../date/local-date';
import { t } from '../../core/i18n/t';
import { TPipe } from '../../core/i18n/t.pipe';
import { SampleLockService } from '../../core/onboarding/sample-lock.service';

@Component({
  selector: 'app-quick-add',
  standalone: true,
  imports: [TPipe, MoneyInputDirective, ReactiveFormsModule, RouterLink, MerchantSuggestionsComponent, SmartMatchComponent],
  templateUrl: './quick-add.component.html',
  styleUrl: './quick-add.component.scss',
})
export class QuickAddComponent implements OnInit {
  private readonly sampleLock = inject(SampleLockService);
  protected readonly cur = inject(CurrencyService);
  private readonly fb = inject(FormBuilder);
  private readonly ledger = inject(LedgerService);
  private readonly offline = inject(OfflineSyncService);
  private readonly toast = inject(ToastService);
  private readonly router = inject(Router);

  readonly saved = output<TransactionPublic>();
  readonly closed = output<void>();

  @ViewChild('amountInput') private amountInput?: ElementRef<HTMLInputElement>;

  readonly accounts = signal<AccountPublic[]>([]);
  private readonly allCategories = signal<CategoryPublic[]>([]);
  private readonly host = inject<ElementRef<HTMLElement>>(ElementRef);
  private readonly recentIds = signal<string[]>([]);
  readonly loading = signal(true);
  readonly repeats = signal<RecentExpense[]>([]);
  readonly submitting = signal(false);
  readonly preview = signal(false);
  readonly error = signal<string | null>(null);

  readonly form = this.fb.nonNullable.group({
    amount: [null as number | null, [Validators.required, Validators.min(0.01)]],
    merchant: [''],
    category_id: [''],
    account_id: ['', Validators.required],
  });

  readonly categoryId = toSignal(this.form.controls.category_id.valueChanges, { initialValue: '' });
  readonly accountId = toSignal(this.form.controls.account_id.valueChanges, { initialValue: '' });
  readonly merchant = toSignal(this.form.controls.merchant.valueChanges, { initialValue: '' });
  readonly merchantFocused = signal(false);
  /** True once the user taps a category chip, so Smart match stops overriding it. */
  readonly categoryChosen = signal(false);

  /** Recently used categories first, then the rest in their usual order. */
  readonly categories = computed(() => {
    const recent = this.recentIds();
    const all = this.allCategories();
    const rank = (c: CategoryPublic) => {
      const i = recent.indexOf(c.id);
      return i === -1 ? recent.length : i;
    };
    return [...all].sort((a, b) => rank(a) - rank(b));
  });

  ngOnInit(): void {
    forkJoin({
      onboarding: this.ledger.getOnboardingStatus(),
      accounts: this.ledger.listAccounts(),
      categories: this.ledger.listCategories('expense'),
      defaults: this.ledger.getQuickDefaults(),
    }).subscribe({
      next: ({ onboarding, accounts, categories, defaults }) => {
        this.preview.set(onboarding.sample_data_active);
        this.accounts.set(accounts);
        this.allCategories.set(categories);
        this.recentIds.set(defaults.recent_category_ids);
        this.repeats.set(defaults.recent_expenses ?? []);
        const account =
          accounts.find((a) => a.id === defaults.account_id)?.id ?? accounts[0]?.id ?? '';
        const category = categories.some((c) => c.id === defaults.category_id) ? defaults.category_id! : '';
        this.form.patchValue({ account_id: account, category_id: category });
        this.loading.set(false);
        setTimeout(() => {
          this.host.nativeElement
            .querySelectorAll('.chip.on')
            .forEach((chip) => chip.scrollIntoView({ block: 'nearest', inline: 'nearest' }));
          this.amountInput?.nativeElement.focus();
        }, 250);
      },
      error: () => {
        this.loading.set(false);
        this.error.set(t('Could not load your accounts. Try again.'));
      },
    });
  }

  /** One tap fills the form from an earlier expense; the user only has to confirm. */
  repeat(r: RecentExpense): void {
    this.categoryChosen.set(true);
    this.form.patchValue({
      amount: Number(r.amount),
      merchant: r.merchant ?? '',
      category_id: r.category_id ?? '',
      account_id: r.account_id,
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

  moreOptions(): void {
    const v = this.form.getRawValue();
    const queryParams: Record<string, string> = {};
    if (v.amount) queryParams['amount'] = String(v.amount);
    if (v.merchant.trim()) queryParams['merchant'] = v.merchant.trim();
    if (v.category_id) queryParams['category'] = v.category_id;
    if (v.account_id) queryParams['account'] = v.account_id;
    this.closed.emit();
    void this.router.navigate(['/expenses/new'], { queryParams });
  }

  submit(): void {
    if (this.preview()) {
      void this.sampleLock.explain().then((cleared) => cleared && this.closed.emit());
      return;
    }
    if (this.submitting()) return;
    if (this.form.invalid) {
      this.form.markAllAsTouched();
      return;
    }
    const v = this.form.getRawValue();
    this.submitting.set(true);
    this.error.set(null);
    const body = {
      client_key: crypto.randomUUID(),
      account_id: v.account_id,
      category_id: v.category_id || null,
      amount: Number(v.amount),
      occurred_on: localToday(),
      merchant: v.merchant.trim() || null,
    };
    if (!navigator.onLine) {
      this.saveOnDevice(body);
      return;
    }
    this.ledger
      .createExpense(body)
      .subscribe({
        next: (txn) => {
          this.submitting.set(false);
          this.ledger.changed.next();
          this.saved.emit(txn);
        },
        error: (err) => {
          if (err?.status === 0) {
            this.saveOnDevice(body);
            return;
          }
          this.submitting.set(false);
          if (isSampleLock(err)) {
            this.preview.set(true);
            return;
          }
          this.error.set(apiErrorMessage(err, t('Could not save expense.')));
        },
      });
  }

  private saveOnDevice(body: Record<string, unknown>): void {
    this.offline.enqueueExpenseDraft(body).subscribe({
      next: () => {
        this.submitting.set(false);
        this.toast.show(t('Saved on this phone. It syncs when you are online.'));
        this.ledger.changed.next();
        this.closed.emit();
      },
      error: () => {
        this.submitting.set(false);
        this.error.set(t("You're offline and this couldn't be saved on the phone. Try again."));
      },
    });
  }
}
