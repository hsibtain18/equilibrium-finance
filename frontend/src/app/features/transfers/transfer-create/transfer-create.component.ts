import { Component, OnInit, inject, signal } from '@angular/core';
import { FormBuilder, ReactiveFormsModule, Validators } from '@angular/forms';
import { Router, RouterLink } from '@angular/router';

import { AccountPublic } from '../../../core/api/ledger.models';
import { LedgerService } from '../../../core/api/ledger.service';

@Component({
  selector: 'app-transfer-create',
  standalone: true,
  imports: [ReactiveFormsModule, RouterLink],
  templateUrl: './transfer-create.component.html',
  styleUrl: './transfer-create.component.scss',
})
export class TransferCreateComponent implements OnInit {
  private readonly fb = inject(FormBuilder);
  private readonly ledger = inject(LedgerService);
  private readonly router = inject(Router);

  readonly accounts = signal<AccountPublic[]>([]);
  readonly submitting = signal(false);
  readonly error = signal<string | null>(null);

  readonly form = this.fb.nonNullable.group({
    from_account_id: ['', Validators.required],
    to_account_id: ['', Validators.required],
    amount: [0, [Validators.required, Validators.min(0.01)]],
    occurred_on: [new Date().toISOString().slice(0, 10), Validators.required],
    note: [''],
  });

  ngOnInit(): void {
    this.ledger.getOnboardingStatus().subscribe({
      next: (ob) => {
        if (ob.sample_data_active) {
          void this.router.navigateByUrl('/home?sampleLock=1');
          return;
        }
        this.ledger.listAccounts().subscribe({
          next: (accounts) => {
            this.accounts.set(accounts);
            if (accounts.length >= 2) {
              this.form.patchValue({
                from_account_id: accounts[0].id,
                to_account_id: accounts[1].id,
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
    if (this.form.invalid || this.submitting()) {
      this.form.markAllAsTouched();
      return;
    }
    this.submitting.set(true);
    this.error.set(null);
    const value = this.form.getRawValue();
    this.ledger
      .createTransfer({
        from_account_id: value.from_account_id,
        to_account_id: value.to_account_id,
        amount: value.amount,
        occurred_on: value.occurred_on,
        note: value.note || null,
      })
      .subscribe({
        next: () => {
          this.submitting.set(false);
          void this.router.navigateByUrl('/accounts');
        },
        error: (err) => {
          this.submitting.set(false);
          if (err?.status === 409) {
            void this.router.navigateByUrl('/home?sampleLock=1');
            return;
          }
          this.error.set(err?.error?.detail ?? 'Could not transfer.');
        },
      });
  }
}
