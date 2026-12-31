import { Injectable, inject, signal } from '@angular/core';
import { Observable, from, of, throwError } from 'rxjs';
import { catchError, finalize, map, shareReplay, switchMap, tap } from 'rxjs/operators';

import { LedgerService, RichExpensePayload, TransactionCreatePayload, TransferPayload } from '../api/ledger.service';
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
import { t } from '../i18n/t';
import { WaitingEntry, describeDraft } from './waiting-entry';

const RETRY_EVERY_MS = 30_000;

type SyncResult = { pushed: number; total: number; local_pushed: number };

/** No connection, a busy or waking server, or a sign-in that needs renewing: try again later. */
function tryLater(err: unknown): boolean {
  const status = (err as { status?: number })?.status;
  return status !== undefined && (status === 0 || status === 401 || status === 408 || status === 429 || status >= 500);
}

@Injectable({ providedIn: 'root' })
export class OfflineSyncService {
  private readonly ledger = inject(LedgerService);
  private readonly auth = inject(AuthService);
  private started = false;
  private running: Observable<SyncResult> | null = null;
  private queued = 0;

  readonly localPending = signal(0);
  /** The entries themselves, so screens can list them until the server has them. */
  readonly waiting = signal<WaitingEntry[]>([]);

  startAutoSync(): void {
    if (typeof window === 'undefined') return;
    // Another person may have been signed in before; never show their entries while reading.
    this.show([]);
    void this.refreshLocalCount();
    if (this.started) {
      if (navigator.onLine) this.syncNow().subscribe();
      return;
    }
    this.started = true;
    window.addEventListener('online', () => {
      this.syncNow().subscribe();
    });
    if (navigator.onLine && this.auth.getAccessToken()) {
      this.syncNow().subscribe();
    }
    // Being online does not mean the server answered, so keep trying while something waits.
    setInterval(() => {
      if (this.queued && navigator.onLine) this.syncNow().subscribe();
    }, RETRY_EVERY_MS);
  }

  enqueueTransaction(payload: TransactionCreatePayload): Observable<LocalOfflineDraft> {
    return this.enqueue('transaction', payload);
  }

  enqueueTransfer(payload: TransferPayload): Observable<LocalOfflineDraft> {
    return this.enqueue('transfer', payload);
  }

  remove(id: string): Observable<void> {
    return from(deleteLocalDraft(id)).pipe(tap(() => void this.refreshLocalCount()));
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
    return this.enqueue('rich_expense', payload);
  }

  private enqueue(kind: string, payload: unknown): Observable<LocalOfflineDraft> {
    const userId = this.auth.getUserId();
    if (!userId) {
      return throwError(() => new Error('Sign in before saving offline'));
    }
    return from(enqueueLocalDraft(userId, JSON.stringify({ kind, payload }))).pipe(
      tap(() => {
        void this.refreshLocalCount();
        if (navigator.onLine && this.auth.getAccessToken()) {
          this.syncNow().subscribe();
        }
      }),
    );
  }

  listLocal(): Observable<LocalOfflineDraft[]> {
    const userId = this.auth.getUserId();
    if (!userId) {
      this.show([]);
      return of([]);
    }
    return from(listLocalDrafts(userId)).pipe(tap((rows) => this.show(rows)));
  }

  clearOnLogout(): Observable<void> {
    const userId = this.auth.getUserId();
    return from(
      userId ? clearLocalDraftsForUser(userId) : clearAllLocalDrafts(),
    ).pipe(
      tap(() => this.show([])),
      catchError(() => of(undefined)),
      map(() => undefined),
    );
  }

  /** One sync at a time: "back online" fires from several places, and each draft must be sent once. */
  syncNow(): Observable<SyncResult> {
    if (!this.auth.getAccessToken() || !this.auth.getUserId()) {
      return of({ pushed: 0, total: 0, local_pushed: 0 });
    }
    this.running ??= from(this.flushLocalDrafts()).pipe(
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
        if (res.pushed > 0) this.ledger.changed?.next();
      }),
      catchError(() => of({ pushed: 0, total: 0, local_pushed: 0 })),
      finalize(() => (this.running = null)),
      shareReplay({ bufferSize: 1, refCount: false }),
    );
    return this.running;
  }

  private async refreshLocalCount(): Promise<void> {
    try {
      const userId = this.auth.getUserId();
      if (!userId) {
        this.show([]);
        return;
      }
      this.show(await listLocalDrafts(userId));
    } catch {
      this.show([]);
    }
  }

  private show(rows: LocalOfflineDraft[]): void {
    this.queued = rows.filter((r) => r.status === 'queued').length;
    this.localPending.set(rows.length);
    this.waiting.set(rows.map(describeDraft));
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
        if (tryLater(err)) break;
        const message =
          (err as { error?: { detail?: string } })?.error?.detail ||
          (err as Error)?.message ||
          t('Sync failed');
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
      } else if (data['kind'] === 'transaction') {
        this.ledger.createTransaction(data['payload'] as TransactionCreatePayload).subscribe(done);
      } else if (data['kind'] === 'transfer') {
        this.ledger.createTransfer(data['payload'] as TransferPayload).subscribe(done);
      } else if (data['kind'] === 'expense') {
        this.ledger
          .createExpense({
            client_key: data['client_key'] as string | undefined,
            account_id: String(data['account_id']),
            category_id: (data['category_id'] as string | null | undefined) ?? null,
            amount: data['amount'] as string | number,
            occurred_on: String(data['occurred_on']),
            note: (data['note'] as string | null | undefined) ?? null,
            merchant: (data['merchant'] as string | null | undefined) ?? null,
          })
          .subscribe(done);
      } else {
        reject({ status: 400, error: { detail: t('This entry cannot be sent by this version of the app.') } });
      }
    });
  }
}
