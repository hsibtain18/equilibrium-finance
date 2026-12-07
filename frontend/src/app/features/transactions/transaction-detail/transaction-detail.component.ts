import { Component, OnInit, inject, signal } from '@angular/core';
import { FormBuilder, ReactiveFormsModule, Validators } from '@angular/forms';
import { ActivatedRoute, RouterLink } from '@angular/router';

import { TransactionEditPublic, TransactionPublic } from '../../../core/api/ledger.models';
import { LedgerService } from '../../../core/api/ledger.service';

@Component({
  selector: 'app-transaction-detail',
  standalone: true,
  imports: [ReactiveFormsModule, RouterLink],
  templateUrl: './transaction-detail.component.html',
  styleUrl: './transaction-detail.component.scss',
})
export class TransactionDetailComponent implements OnInit {
  private readonly route = inject(ActivatedRoute);
  private readonly fb = inject(FormBuilder);
  private readonly ledger = inject(LedgerService);

  readonly txn = signal<TransactionPublic | null>(null);
  readonly edits = signal<TransactionEditPublic[]>([]);
  readonly receiptPreview = signal<string | null>(null);
  readonly saving = signal(false);
  readonly message = signal<string | null>(null);
  readonly error = signal<string | null>(null);

  readonly form = this.fb.nonNullable.group({
    merchant: [''],
    note: [''],
    tags: [''],
    occurred_on: ['', Validators.required],
    amount: [0, [Validators.required, Validators.min(0.01)]],
  });

  ngOnInit(): void {
    const id = this.route.snapshot.paramMap.get('id');
    if (!id) {
      this.error.set('Missing transaction id');
      return;
    }
    this.load(id);
  }

  load(id: string): void {
    this.ledger.getTransaction(id).subscribe({
      next: (txn) => {
        this.txn.set(txn);
        this.receiptPreview.set(this.ledger.receiptAbsoluteUrl(txn.receipt_url));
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
    this.ledger.listEdits(id).subscribe({
      next: (edits) => this.edits.set(edits),
      error: () => this.edits.set([]),
    });
  }

  save(): void {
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
        amount: v.amount,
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
          this.error.set(err?.error?.detail ?? 'Could not save');
        },
      });
  }

  onReceiptSelected(event: Event): void {
    const current = this.txn();
    const input = event.target as HTMLInputElement;
    const file = input.files?.[0];
    if (!current || !file) return;
    this.ledger.uploadReceipt(current.id, file).subscribe({
      next: (txn) => {
        this.txn.set(txn);
        this.receiptPreview.set(this.ledger.receiptAbsoluteUrl(txn.receipt_url));
        this.message.set('Receipt uploaded');
        this.load(txn.id);
      },
      error: (err) => this.error.set(err?.error?.detail ?? 'Receipt upload failed'),
    });
    input.value = '';
  }
}
