import { Component, OnInit, inject, signal } from '@angular/core';
import { FormBuilder, ReactiveFormsModule, Validators } from '@angular/forms';
import { Router, RouterLink } from '@angular/router';

import { LedgerService } from '../../../core/api/ledger.service';
import { SampleBannerComponent, isSampleLock } from '../../../shared/sample-banner/sample-banner.component';
import { apiErrorMessage } from '../../../core/api/api-status.service';
import { CurrencyService } from '../../../core/currency/currency.service';
import { MoneyInputDirective } from '../../../shared/money/money-input.directive';
import { amountWidthCh } from '../../../shared/money/money-format';
import { t } from '../../../core/i18n/t';
import { TPipe } from '../../../core/i18n/t.pipe';
import { SampleLockService } from '../../../core/onboarding/sample-lock.service';

@Component({
  selector: 'app-account-create',
  standalone: true,
  imports: [TPipe, MoneyInputDirective, ReactiveFormsModule, RouterLink, SampleBannerComponent],
  templateUrl: './account-create.component.html',
  styleUrl: './account-create.component.scss',
})
export class AccountCreateComponent implements OnInit {
  private readonly sampleLock = inject(SampleLockService);
  readonly widthCh = amountWidthCh;
  protected readonly cur = inject(CurrencyService);
  private readonly fb = inject(FormBuilder);
  private readonly ledger = inject(LedgerService);
  private readonly router = inject(Router);

  readonly submitting = signal(false);
  readonly preview = signal(false);
  readonly error = signal<string | null>(null);
  readonly types = [
    { value: 'bank', label: t('Bank'), icon: 'account_balance' },
    { value: 'cash', label: t('Cash'), icon: 'payments' },
    { value: 'wallet', label: t('Wallet'), icon: 'account_balance_wallet' },
    { value: 'credit', label: t('Credit'), icon: 'credit_card' },
  ] as const;

  readonly form = this.fb.nonNullable.group({
    name: ['', [Validators.required, Validators.maxLength(120)]],
    account_type: ['bank' as 'bank' | 'cash' | 'wallet' | 'credit', Validators.required],
    opening_balance: [null as number | null],
  });

  ngOnInit(): void {
    this.ledger.getOnboardingStatus().subscribe({
      next: (ob) => {
        this.preview.set(ob.sample_data_active);
      },
    });
  }

  submit(): void {
    if (this.preview()) return void this.sampleLock.explain();
    if (this.form.invalid || this.submitting()) {
      this.form.markAllAsTouched();
      return;
    }
    this.submitting.set(true);
    this.error.set(null);
    const value = this.form.getRawValue();
    this.ledger
      .createAccount({
        name: value.name.trim(),
        account_type: value.account_type,
        currency_code: this.cur.code(),
        opening_balance: value.opening_balance ?? 0,
      })
      .subscribe({
        next: () => {
          this.submitting.set(false);
          void this.router.navigateByUrl('/accounts');
        },
        error: (err) => {
          this.submitting.set(false);
          if (isSampleLock(err)) {
            this.preview.set(true);
            return;
          }
          this.error.set(apiErrorMessage(err, t('Could not create account.')));
        },
      });
  }
}
