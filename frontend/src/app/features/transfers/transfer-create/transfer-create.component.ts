import { Component, OnInit, inject, signal } from '@angular/core';
import { FormBuilder, ReactiveFormsModule, Validators } from '@angular/forms';
import { Router, RouterLink } from '@angular/router';

import { AccountPublic } from '../../../core/api/ledger.models';
import { LedgerService } from '../../../core/api/ledger.service';
import { SampleBannerComponent, isSampleLock } from '../../../shared/sample-banner/sample-banner.component';
import { apiErrorMessage } from '../../../core/api/api-status.service';
import { CurrencyService } from '../../../core/currency/currency.service';
import { MoneyInputDirective } from '../../../shared/money/money-input.directive';
import { amountWidthCh } from '../../../shared/money/money-format';
import { OfflineSyncService } from '../../../core/offline/offline-sync.service';
import { ToastService } from '../../../shared/toast/toast.service';
import { localToday } from '../../../shared/date/local-date';
import { t } from '../../../core/i18n/t';
import { TPipe } from '../../../core/i18n/t.pipe';
import { SampleLockService } from '../../../core/onboarding/sample-lock.service';

@Component({
  selector: 'app-transfer-create',
  standalone: true,
  imports: [TPipe, MoneyInputDirective, ReactiveFormsModule, RouterLink, SampleBannerComponent],
  templateUrl: './transfer-create.component.html',
  styleUrl: './transfer-create.component.scss',
})
export class TransferCreateComponent implements OnInit {
  private readonly sampleLock = inject(SampleLockService);
  readonly widthCh = amountWidthCh;
  protected readonly cur = inject(CurrencyService);
  private readonly fb = inject(FormBuilder);
  private readonly ledger = inject(LedgerService);
  private readonly router = inject(Router);
  private readonly offline = inject(OfflineSyncService);
  private readonly toast = inject(ToastService);

  readonly accounts = signal<AccountPublic[]>([]);
  readonly submitting = signal(false);
  readonly preview = signal(false);
  readonly error = signal<string | null>(null);

  readonly form = this.fb.nonNullable.group({
    from_account_id: ['', Validators.required],
    to_account_id: ['', Validators.required],
    amount: [null as number | null, [Validators.required, Validators.min(0.01)]],
    occurred_on: [localToday(), Validators.required],
    note: [''],
  });

  ngOnInit(): void {
    this.ledger.getOnboardingStatus().subscribe({
      next: (ob) => {
        this.preview.set(ob.sample_data_active);
        this.ledger.listAccounts().subscribe({
          next: (accounts) => {
            this.accounts.set(accounts);
            if (accounts.length >= 1) {
              this.form.patchValue({
                from_account_id: accounts[0].id,
                to_account_id: accounts[1]?.id ?? '',
              });
            }
          },
        });
      },
      error: () => {
        this.ledger.listAccounts().subscribe({ next: (a) => this.accounts.set(a) });
      },
    });
  }

  swap(): void {
    const { from_account_id, to_account_id } = this.form.getRawValue();
    this.form.patchValue({ from_account_id: to_account_id, to_account_id: from_account_id });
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
    const body = {
      client_key: crypto.randomUUID(),
      from_account_id: value.from_account_id,
      to_account_id: value.to_account_id,
      amount: value.amount ?? 0,
      occurred_on: value.occurred_on,
      note: value.note || null,
    };
    if (!navigator.onLine) {
      this.saveOnDevice(body);
      return;
    }
    this.ledger
      .createTransfer(body)
      .subscribe({
        next: () => {
          this.submitting.set(false);
          void this.router.navigateByUrl('/accounts');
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
          this.error.set(apiErrorMessage(err, t('Could not transfer.')));
        },
      });
  }

  private saveOnDevice(body: Parameters<OfflineSyncService['enqueueTransfer']>[0]): void {
    this.offline.enqueueTransfer(body).subscribe({
      next: () => {
        this.submitting.set(false);
        this.toast.show(t('Saved on this phone. It syncs when you are online.'));
        void this.router.navigateByUrl('/transactions');
      },
      error: () => {
        this.submitting.set(false);
        this.error.set(t("You're offline and this couldn't be saved on the phone. Try again."));
      },
    });
  }
}
