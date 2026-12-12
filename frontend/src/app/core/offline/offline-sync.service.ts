import { Injectable, inject, signal } from '@angular/core';
import { Observable, from, of, throwError } from 'rxjs';
import { catchError, map, switchMap, tap } from 'rxjs/operators';

import { LedgerService, RichExpensePayload } from '../api/ledger.service';
import { AuthService } from '../auth/auth.service';
import {
  LocalOfflineDraft,
  clearAllLocalDrafts,
  clearLocalDraftsForUser,
  deleteLocalDraft,
  enqueueLocalDraft,
  listLocalDrafts,
  markLocalDraftFailed,
} from './offline-db';

@Injectable({ providedIn: 'root' })
export class OfflineSyncService {
  private readonly ledger = inject(LedgerService);
  private readonly auth = inject(AuthService);
  private started = false;

  readonly localPending = signal(0);

  startAutoSync(): void {
    if (this.started || typeof window === 'undefined') return;
    this.started = true;
    void this.refreshLocalCount();
    window.addEventListener('online', () => {
      this.syncNow().subscribe();
    });
    if (navigator.onLine && this.auth.getAccessToken()) {
      this.syncNow().subscribe();
    }
  }

  enqueueExpenseDraft(payload: Record<string, unknown>): Observable<LocalOfflineDraft> {
    const userId = this.auth.getUserId();
    if (!userId) {
      return throwError(() => new Error('Sign in before queuing offline drafts'));
    }
    const payload_json = JSON.stringify({ kind: 'expense', ...payload });
    return from(enqueueLocalDraft(userId, payload_json)).pipe(
      tap(() => {
        void this.refreshLocalCount();
        if (typeof navigator !== 'undefined' && navigator.onLine && this.auth.getAccessToken()) {
          this.syncNow().subscribe();
        }
      }),
    );
  }

  /** Save a full expense, splits included, on this device to send when the connection is back. */
  enqueueRichExpense(payload: RichExpensePayload): Observable<LocalOfflineDraft> {
    const userId = this.auth.getUserId();
    if (!userId) {
      return throwError(() => new Error('Sign in before saving offline'));
    }
    const payload_json = JSON.stringify({ kind: 'rich_expense', payload });
    return from(enqueueLocalDraft(userId, payload_json)).pipe(
      tap(() => {
        void this.refreshLocalCount();
        if (typeof navigator !== 'undefined' && navigator.onLine && this.auth.getAccessToken()) {
          this.syncNow().subscribe();
        }
      }),
    );
  }

  listLocal(): Observable<LocalOfflineDraft[]> {
    const userId = this.auth.getUserId();
    if (!userId) {
      this.localPending.set(0);
      return of([]);
    }
    return from(listLocalDrafts(userId)).pipe(tap((rows) => this.localPending.set(rows.length)));
  }

  clearOnLogout(): Observable<void> {
    const userId = this.auth.getUserId();
    return from(
      userId ? clearLocalDraftsForUser(userId) : clearAllLocalDrafts(),
    ).pipe(
      tap(() => this.localPending.set(0)),
      catchError(() => of(undefined)),
      map(() => undefined),
    );
  }

  syncNow(): Observable<{ pushed: number; total: number; local_pushed: number }> {
    if (!this.auth.getAccessToken() || !this.auth.getUserId()) {
      return of({ pushed: 0, total: 0, local_pushed: 0 });
    }
    return from(this.flushLocalDrafts()).pipe(
      switchMap((local_pushed) =>
        this.ledger.pushOfflineDrafts().pipe(
          map((res) => ({
            pushed: res.pushed + local_pushed,
            total: res.total + local_pushed,
            local_pushed,
          })),
          catchError(() => of({ pushed: local_pushed, total: local_pushed, local_pushed })),
        ),
      ),
      tap((res) => {
        void this.refreshLocalCount();
        if (res.pushed > 0) {
          console.info(`[offline-sync] pushed ${res.pushed}/${res.total} drafts`);
        }
      }),
      catchError(() => of({ pushed: 0, total: 0, local_pushed: 0 })),
    );
  }

  private async refreshLocalCount(): Promise<void> {
    try {
      const userId = this.auth.getUserId();
      if (!userId) {
        this.localPending.set(0);
        return;
      }
      const rows = await listLocalDrafts(userId);
      this.localPending.set(rows.length);
    } catch {
      this.localPending.set(0);
    }
  }

  private async flushLocalDrafts(): Promise<number> {
    const userId = this.auth.getUserId();
    if (!userId) return 0;
    let pushed = 0;
    let drafts: LocalOfflineDraft[] = [];
    try {
      drafts = await listLocalDrafts(userId);
    } catch {
      return 0;
    }
    for (const draft of drafts) {
      // Drafts that already failed for a real reason are kept for the user to see, not retried forever.
      if (draft.status === 'failed') continue;
      try {
        const data = JSON.parse(draft.payload_json) as Record<string, unknown>;
        await this.sendDraft(data);
        await deleteLocalDraft(draft.id);
        pushed += 1;
      } catch (err) {
        const status = (err as { status?: number })?.status;
        // No connection or a server hiccup: leave it queued and try again on the next sync.
        if (status === 0 || (typeof status === 'number' && status >= 500)) break;
        const message =
          (err as { error?: { detail?: string } })?.error?.detail ||
          (err as Error)?.message ||
          'Sync failed';
        await markLocalDraftFailed(draft.id, String(message));
      }
    }
    return pushed;
  }

  private sendDraft(data: Record<string, unknown>): Promise<void> {
    return new Promise<void>((resolve, reject) => {
      const done = { next: () => resolve(), error: (err: unknown) => reject(err) };
      if (data['kind'] === 'rich_expense') {
        this.ledger.createRichExpense(data['payload'] as RichExpensePayload).subscribe(done);
      } else if (data['kind'] === 'expense') {
        this.ledger
          .createExpense({
            account_id: String(data['account_id']),
            category_id: (data['category_id'] as string | null | undefined) ?? null,
            amount: data['amount'] as string | number,
            occurred_on: String(data['occurred_on']),
            note: (data['note'] as string | null | undefined) ?? null,
            merchant: (data['merchant'] as string | null | undefined) ?? null,
          })
          .subscribe(done);
      } else {
        reject(new Error('Unsupported draft kind'));
      }
    });
  }
}
