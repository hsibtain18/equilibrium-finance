import { Component, OnInit, inject, signal } from '@angular/core';
import { FormBuilder, ReactiveFormsModule } from '@angular/forms';
import { RouterLink } from '@angular/router';

import { AccountPublic, CategoryPublic, TransactionPublic } from '../../../core/api/ledger.models';
import { LedgerService } from '../../../core/api/ledger.service';

@Component({
  selector: 'app-transactions-list',
  standalone: true,
  imports: [ReactiveFormsModule, RouterLink],
  templateUrl: './transactions-list.component.html',
  styleUrl: './transactions-list.component.scss',
})
export class TransactionsListComponent implements OnInit {
  private readonly fb = inject(FormBuilder);
  private readonly ledger = inject(LedgerService);

  readonly rows = signal<TransactionPublic[]>([]);
  readonly accounts = signal<AccountPublic[]>([]);
  readonly categories = signal<CategoryPublic[]>([]);
  readonly edits = signal<{ id: string; summary: string; at: string }[]>([]);
  readonly error = signal<string | null>(null);

  readonly filters = this.fb.nonNullable.group({
    q: [''],
    txn_type: [''],
    account_id: [''],
    category_id: [''],
    tag: [''],
  });

  ngOnInit(): void {
    this.ledger.listAccounts().subscribe((a) => this.accounts.set(a));
    this.ledger.listCategories().subscribe((c) => this.categories.set(c));
    this.search();
  }

  search(): void {
    const value = this.filters.getRawValue();
    this.ledger
      .listTransactions({
        q: value.q || undefined,
        txn_type: value.txn_type || undefined,
        account_id: value.account_id || undefined,
        category_id: value.category_id || undefined,
        tag: value.tag || undefined,
        limit: 100,
      })
      .subscribe({
        next: (rows) => this.rows.set(rows),
        error: () => this.error.set('Could not load transactions.'),
      });
  }

  exportCsv(): void {
    this.ledger.exportCsv().subscribe({
      next: (blob) => {
        const url = URL.createObjectURL(blob);
        const a = document.createElement('a');
        a.href = url;
        a.download = 'transactions.csv';
        a.click();
        URL.revokeObjectURL(url);
      },
    });
  }

  showEdits(id: string): void {
    this.ledger.listEdits(id).subscribe({
      next: (items) =>
        this.edits.set(
          items.map((e) => ({ id: e.id, summary: e.change_summary, at: e.created_at })),
        ),
    });
  }

  quickTag(id: string, tags: string | null | undefined): void {
    const next = prompt('Tags (comma-separated)', tags ?? '') ?? null;
    if (next === null) return;
    this.ledger.updateTransaction(id, { tags: next }).subscribe({
      next: () => this.search(),
    });
  }
}
