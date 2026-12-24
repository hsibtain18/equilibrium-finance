import { DatePipe, TitleCasePipe } from '@angular/common';
import { Component, DestroyRef, OnInit, inject, signal } from '@angular/core';
import { takeUntilDestroyed } from '@angular/core/rxjs-interop';
import { FormBuilder, ReactiveFormsModule, Validators } from '@angular/forms';
import { ActivatedRoute, Router, RouterLink } from '@angular/router';

import { SplitLine, TransactionEditPublic, TransactionPublic } from '../../../core/api/ledger.models';
import { LedgerService } from '../../../core/api/ledger.service';
import { saveBinaryFile } from '../../../shared/files/save-file';
import { SampleBannerComponent, isSampleLock } from '../../../shared/sample-banner/sample-banner.component';
import { apiErrorMessage } from '../../../core/api/api-status.service';
import { CurrencyService } from '../../../core/currency/currency.service';
import { SkeletonComponent } from '../../../shared/skeleton/skeleton.component';
import { TransactionActionsService } from '../../../shared/transactions/transaction-actions.service';
import { MoneyPipe } from '../../../shared/money/money.pipe';
import { MoneyInputDirective } from '../../../shared/money/money-input.directive';

@Component({
  selector: 'app-transaction-detail',
  standalone: true,
  imports: [MoneyInputDirective, MoneyPipe, SkeletonComponent, DatePipe, ReactiveFormsModule, RouterLink, SampleBannerComponent, TitleCasePipe],
  templateUrl: './transaction-detail.component.html',
  styleUrl: './transaction-detail.component.scss',
})
export class TransactionDetailComponent implements OnInit {
  protected readonly cur = inject(CurrencyService);
  private readonly route = inject(ActivatedRoute);
  private readonly destroyRef = inject(DestroyRef);
  private readonly router = inject(Router);
  private readonly fb = inject(FormBuilder);
  private readonly ledger = inject(LedgerService);
  private readonly actions = inject(TransactionActionsService);
  readonly deleting = signal(false);

  readonly txn = signal<TransactionPublic | null>(null);
  readonly edits = signal<TransactionEditPublic[]>([]);
  readonly splits = signal<SplitLine[]>([]);
  /** A link typed into the expense; uploaded files use the two signals below. */
  readonly receiptPreview = signal<string | null>(null);
  readonly receiptBlob = signal<Blob | null>(null);
  readonly receiptImage = signal<string | null>(null);
  readonly saving = signal(false);
  readonly message = signal<string | null>(null);
  readonly preview = signal(false);
  readonly error = signal<string | null>(null);

  readonly form = this.fb.nonNullable.group({
    merchant: [''],
    note: [''],
    tags: [''],
    occurred_on: ['', Validators.required],
    amount: [null as number | null, [Validators.required, Validators.min(0.01)]],
  });

  ngOnInit(): void {
    this.destroyRef.onDestroy(() => this.forgetReceipt());
    // The panel stays mounted while the user taps another row, so follow the id.
    this.route.paramMap.pipe(takeUntilDestroyed(this.destroyRef)).subscribe((params) => {
      const id = params.get('id');
      if (!id) {
        this.error.set('Missing transaction id');
        return;
      }
      this.txn.set(null);
      this.error.set(null);
      this.ledger.getOnboardingStatus().subscribe({
        next: (ob) => {
          this.preview.set(ob.sample_data_active);
          this.load(id);
        },
        error: () => this.load(id),
      });
    });
  }

  load(id: string): void {
    this.ledger.getTransaction(id).subscribe({
      next: (txn) => {
        this.txn.set(txn);
        this.showReceipt(txn.receipt_url);
        this.form.patchValue({
          merchant: txn.merchant ?? '',
          note: txn.note ?? '',
          tags: txn.tags ?? '',
          occurred_on: txn.occurred_on,
          amount: Number(txn.amount),
        });
      },
      error: () => this.error.set('Transaction not found'),
    });
    this.ledger.listSplits(id).subscribe({
      next: (lines) => this.splits.set(lines),
      error: () => this.splits.set([]),
    });
    this.ledger.listEdits(id).subscribe({
      next: (edits) => this.edits.set(edits),
      error: () => this.edits.set([]),
    });
  }

  private showReceipt(path: string | null | undefined): void {
    this.forgetReceipt();
    if (!path?.startsWith('/api/v1/receipts/')) {
      this.receiptPreview.set(this.ledger.receiptAbsoluteUrl(path));
      return;
    }
    this.receiptPreview.set(null);
    this.ledger.getReceipt(path).subscribe({
      next: (blob) => {
        this.receiptBlob.set(blob);
        if (blob.type.startsWith('image/')) this.receiptImage.set(URL.createObjectURL(blob));
      },
      error: (err) => this.error.set(apiErrorMessage(err, 'Could not load the receipt')),
    });
  }

  private forgetReceipt(): void {
    const image = this.receiptImage();
    if (image) URL.revokeObjectURL(image);
    this.receiptImage.set(null);
    this.receiptBlob.set(null);
  }

  saveReceipt(): void {
    const blob = this.receiptBlob();
    const path = this.txn()?.receipt_url;
    if (!blob || !path) return;
    const extension = path.slice(path.lastIndexOf('.'));
    saveBinaryFile(blob, `receipt${extension}`).catch(() => this.error.set('Could not save the receipt'));
  }

  save(): void {
    if (this.preview()) return;
    const current = this.txn();
    if (!current || this.form.invalid || this.saving()) {
      this.form.markAllAsTouched();
      return;
    }
    this.saving.set(true);
    this.error.set(null);
    const v = this.form.getRawValue();
    this.ledger
      .updateTransaction(current.id, {
        merchant: v.merchant || '',
        note: v.note || '',
        tags: v.tags || '',
        occurred_on: v.occurred_on,
        amount: v.amount ?? undefined,
      })
      .subscribe({
        next: (txn) => {
          this.txn.set(txn);
          this.saving.set(false);
          this.message.set('Saved');
          this.load(txn.id);
        },
        error: (err) => {
          this.saving.set(false);
          if (isSampleLock(err)) {
            this.preview.set(true);
            return;
          }
          this.error.set(apiErrorMessage(err, 'Could not save'));
        },
      });
  }

  remove(): void {
    const current = this.txn();
    if (!current || this.preview() || this.deleting()) return;
    this.deleting.set(true);
    this.actions.remove([current]).subscribe((outcome) => {
      this.deleting.set(false);
      if (outcome.deleted.length) {
        void this.router.navigate(['/transactions']);
      } else {
        this.error.set(outcome.failed[0]?.reason ?? 'Could not delete');
      }
    });
  }

  onReceiptSelected(event: Event): void {
    if (this.preview()) return;
    const current = this.txn();
    const input = event.target as HTMLInputElement;
    const file = input.files?.[0];
    if (!current || !file) return;
    this.ledger.uploadReceipt(current.id, file).subscribe({
      next: (txn) => {
        this.txn.set(txn);
        this.message.set('Receipt uploaded');
        this.load(txn.id);
      },
      error: (err) => {
        if (isSampleLock(err)) {
          this.preview.set(true);
          return;
        }
        this.error.set(apiErrorMessage(err, 'Receipt upload failed'));
      },
    });
    input.value = '';
  }
}

