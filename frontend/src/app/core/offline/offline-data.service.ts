import { Injectable, inject } from '@angular/core';
import { Observable, forkJoin, of } from 'rxjs';
import { debounceTime, map, switchMap, tap } from 'rxjs/operators';

import { localToday } from '../../shared/date/local-date';
import { ApiStatusService } from '../api/api-status.service';
import { TransactionPublic } from '../api/ledger.models';
import { LedgerService } from '../api/ledger.service';
import { AuthService } from '../auth/auth.service';
import { readSaved, writeSaved } from './saved-copy';

export interface MonthLog {
  month: string;
  savedAt: string;
  rows: TransactionPublic[];
}

const KEY = 'month-log';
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
      this.status.ledgerWritten.pipe(debounceTime(1500)).subscribe(() => this.saveMonthLog());
      window.addEventListener('online', () => this.refresh());
      // Coming back to the app picks up entries made on another device.
      document.addEventListener('visibilitychange', () => {
        if (document.visibilityState === 'visible') this.saveMonthLog();
      });
    }
    this.refresh();
  }

  refresh(): void {
    if (!this.canReach()) return;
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
    ];
    reads.forEach((read) => read.subscribe({ error: () => undefined }));
    this.saveMonthLog();
  }

  /** This month's transactions as last seen, or null. */
  monthLog(): MonthLog | null {
    const userId = this.auth.getUserId();
    const log = userId ? readSaved<MonthLog>(userId, KEY) : undefined;
    return log && log.month === localToday().slice(0, 7) ? log : null;
  }

  private saveMonthLog(): void {
    const userId = this.auth.getUserId();
    if (!userId || !this.canReach()) return;
    const now = new Date();
    this.fetchRange(
      new Date(now.getFullYear(), now.getMonth(), 1),
      new Date(now.getFullYear(), now.getMonth() + 1, 0),
    )
      .pipe(
        tap((rows) =>
          writeSaved(userId, KEY, { month: localToday(now).slice(0, 7), savedAt: new Date().toISOString(), rows }),
        ),
      )
      .subscribe({ error: () => undefined });
  }

  /** Newest first. A full page means there may be more, so the date range is halved. */
  private fetchRange(from: Date, to: Date): Observable<TransactionPublic[]> {
    return this.ledger.listTransactions({ date_from: localToday(from), date_to: localToday(to), limit: PAGE }).pipe(
      switchMap((rows) => {
        if (rows.length < PAGE || from.getDate() >= to.getDate()) return of(rows);
        const mid = Math.floor((from.getDate() + to.getDate()) / 2);
        const day = (d: number) => new Date(from.getFullYear(), from.getMonth(), d);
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
