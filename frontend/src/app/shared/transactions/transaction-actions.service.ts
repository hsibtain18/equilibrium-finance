import { Injectable, inject } from '@angular/core';
import { Observable, catchError, forkJoin, map, of, switchMap } from 'rxjs';

import { apiErrorMessage } from '../../core/api/api-status.service';
import { TransactionPublic } from '../../core/api/ledger.models';
import { LedgerService } from '../../core/api/ledger.service';
import { ToastService } from '../toast/toast.service';
import { t } from '../../core/i18n/t';

export interface DeleteOutcome {
  deleted: TransactionPublic[];
  failed: { txn: TransactionPublic; reason: string }[];
}

/**
 * Delete with a safety net: the money goes back on the account straight away, and an "Undo"
 * toast re-creates the same transaction if it was a mistake.
 */
@Injectable({ providedIn: 'root' })
export class TransactionActionsService {
  private readonly ledger = inject(LedgerService);
  private readonly toast = inject(ToastService);

  /** Delete one or many. Emits once, after every request has finished. */
  remove(rows: TransactionPublic[]): Observable<DeleteOutcome> {
    return forkJoin(
      rows.map((txn) =>
        this.ledger.deleteTransaction(txn.id).pipe(
          map(() => ({ txn, error: null as string | null })),
          catchError((err) => of({ txn, error: apiErrorMessage(err, t('Could not delete')) })),
        ),
      ),
    ).pipe(
      map((results) => ({
        deleted: results.filter((r) => !r.error).map((r) => r.txn),
        failed: results.filter((r) => r.error).map((r) => ({ txn: r.txn, reason: r.error as string })),
      })),
      switchMap((outcome) => {
        this.ledger.changed.next();
        this.announce(outcome);
        return of(outcome);
      }),
    );
  }

  private announce(outcome: DeleteOutcome): void {
    const { deleted, failed } = outcome;
    if (!deleted.length) {
      this.toast.error(failed[0]?.reason ?? t('Nothing was deleted.'));
      return;
    }
    const text = deleted.length === 1 ? t('Transaction deleted') : t('{0} transactions deleted', deleted.length);
    const note = failed.length ? t(' · {0} could not be deleted', failed.length) : '';
    this.toast.show(text + note, { action: { label: t('Undo'), run: () => this.restore(deleted) } });
  }

  private restore(rows: TransactionPublic[]): void {
    forkJoin(rows.map((txn) => this.recreate(txn))).subscribe({
      next: () => {
        this.ledger.changed.next();
        this.toast.show(rows.length === 1 ? t('Transaction restored') : t('{0} transactions restored', rows.length));
      },
      error: () => this.toast.error(t('Could not restore everything.')),
    });
  }

  private recreate(txn: TransactionPublic): Observable<unknown> {
    if (txn.txn_type === 'transfer' && txn.transfer_account_id) {
      return this.ledger.createTransfer({
        from_account_id: txn.account_id,
        to_account_id: txn.transfer_account_id,
        amount: txn.amount,
        occurred_on: txn.occurred_on,
        note: txn.note,
      });
    }
    return this.ledger
      .createTransaction({
        txn_type: txn.txn_type === 'income' ? 'income' : 'expense',
        account_id: txn.account_id,
        category_id: txn.category_id,
        amount: Number(txn.amount),
        occurred_on: txn.occurred_on,
        merchant: txn.merchant,
        note: txn.note,
      })
      .pipe(
        switchMap((created) =>
          txn.tags ? this.ledger.updateTransaction(created.id, { tags: txn.tags }) : of(created),
        ),
      );
  }
}
