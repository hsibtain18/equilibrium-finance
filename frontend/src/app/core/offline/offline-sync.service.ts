import { Injectable, inject } from '@angular/core';
import { Observable, of } from 'rxjs';
import { catchError, tap } from 'rxjs/operators';

import { LedgerService } from '../api/ledger.service';
import { AuthService } from '../auth/auth.service';

@Injectable({ providedIn: 'root' })
export class OfflineSyncService {
  private readonly ledger = inject(LedgerService);
  private readonly auth = inject(AuthService);
  private started = false;

  startAutoSync(): void {
    if (this.started || typeof window === 'undefined') return;
    this.started = true;
    window.addEventListener('online', () => {
      this.syncNow().subscribe();
    });
    if (navigator.onLine && this.auth.getAccessToken()) {
      this.syncNow().subscribe();
    }
  }

  syncNow(): Observable<{ pushed: number; total: number }> {
    if (!this.auth.getAccessToken()) {
      return of({ pushed: 0, total: 0 });
    }
    return this.ledger.pushOfflineDrafts().pipe(
      tap((res) => {
        if (res.pushed > 0) {
          console.info(`[offline-sync] pushed ${res.pushed}/${res.total} drafts`);
        }
      }),
      catchError(() => of({ pushed: 0, total: 0 })),
    );
  }
}
