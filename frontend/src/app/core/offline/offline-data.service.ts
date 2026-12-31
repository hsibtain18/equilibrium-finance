import { Injectable, inject } from '@angular/core';
import { Observable, forkJoin, of } from 'rxjs';
import { debounceTime, map, switchMap, tap } from 'rxjs/operators';

import { localToday } from '../../shared/date/local-date';
import { ApiStatusService } from '../api/api-status.service';
import { TransactionPublic } from '../api/ledger.models';
import { LedgerService } from '../api/ledger.service';
import { AuthService } from '../auth/auth.service';
import { readSaved, writeSaved } from './saved-copy';

export interface SavedLog {
  savedAt: string;
  rows: TransactionPublic[];
}

const KEY = 'month-log';
/** How far back transactions are kept on the phone: always the whole current month. */
export const SAVED_DAYS = 31;
/** The most the API returns in one request. */
const PAGE = 200;

/** Keeps what the app needs offline up to date while there is a connection. */
@Injectable({ providedIn: 'root' })
export class OfflineDataService {
  private readonly ledger = inject(LedgerService);
  private readonly auth = inject(AuthService);
  private readonly status = inject(ApiStatusService);
  private started = false;

  /** Called each time the signed-in shell opens, so a different user gets their own copy. */
  start(): void {
    if (!this.started) {
      this.started = true;
      this.status.ledgerWritten.pipe(debounceTime(1500)).subscribe(() => this.saveLog());
      window.addEventListener('online', () => this.refresh());
      // Coming back to the app picks up entries made on another device.
      document.addEventListener('visibilitychange', () => {
        if (document.visibilityState === 'visible') this.saveLog();
      });
    }
    this.refresh();
  }

  refresh(): void {
    if (!this.canReach()) return;
    const now = new Date();
    // The interceptor saves each answer, so screens never opened online still work offline.
    const reads: Observable<unknown>[] = [
      this.auth.loadMe(),
      this.ledger.getOnboardingStatus(),
      this.ledger.getSettings(),
      this.ledger.listAccounts(),
      this.ledger.listCategories(),
      this.ledger.listCategories('expense'),
      this.ledger.listCategories('income'),
      this.ledger.listPeople(),
      this.ledger.listGroups(),
      this.ledger.getQuickDefaults(),
      this.ledger.getHomeSummary(),
      this.ledger.listBudgets(),
      this.ledger.listSavings(),
      this.ledger.listRecurring(),
      this.ledger.monthlyReport(now.getFullYear(), now.getMonth() + 1),
    ];
    reads.forEach((read) => read.subscribe({ error: () => undefined }));
    this.saveLog();
  }

  /** The last month of transactions as last seen, or null. */
  savedLog(): SavedLog | null {
    const userId = this.auth.getUserId();
    return (userId && readSaved<SavedLog>(userId, KEY)) || null;
  }

  private saveLog(): void {
    const userId = this.auth.getUserId();
    if (!userId || !this.canReach()) return;
    const now = new Date();
    this.fetchRange(
      new Date(now.getFullYear(), now.getMonth(), now.getDate() - (SAVED_DAYS - 1)),
      // To the end of this month, so entries dated ahead are kept too.
      new Date(now.getFullYear(), now.getMonth() + 1, 0),
    )
      .pipe(tap((rows) => writeSaved(userId, KEY, { savedAt: new Date().toISOString(), rows })))
      .subscribe({ error: () => undefined });
  }

  /** Newest first. A full page means there may be more, so the date range is halved. */
  private fetchRange(from: Date, to: Date): Observable<TransactionPublic[]> {
    return this.ledger.listTransactions({ date_from: localToday(from), date_to: localToday(to), limit: PAGE }).pipe(
      switchMap((rows) => {
        const days = Math.round((to.getTime() - from.getTime()) / 86_400_000);
        if (rows.length < PAGE || days <= 0) return of(rows);
        const day = (n: number) => new Date(from.getFullYear(), from.getMonth(), from.getDate() + n);
        const mid = Math.floor(days / 2);
        return forkJoin([this.fetchRange(day(mid + 1), to), this.fetchRange(from, day(mid))]).pipe(
          map(([later, earlier]) => [...later, ...earlier]),
        );
      }),
    );
  }

  private canReach(): boolean {
    return navigator.onLine && !!this.auth.getAccessToken();
  }
}
