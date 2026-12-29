import { Injectable, inject, signal } from '@angular/core';
import { Router } from '@angular/router';
import { Observable, map, of, tap } from 'rxjs';
import { catchError } from 'rxjs/operators';

import { LedgerService } from '../api/ledger.service';
import { t } from '../i18n/t';

@Injectable({ providedIn: 'root' })
export class SampleLockService {
  private readonly ledger = inject(LedgerService);
  private readonly router = inject(Router);

  readonly locked = signal(false);
  readonly message = signal(
    t('Clear sample data first, then you can add or edit. Sample data is for exploring only.'),
  );

  /** Returns true when writes are allowed. */
  ensureWritable(): Observable<boolean> {
    return this.ledger.getOnboardingStatus().pipe(
      map((ob) => !ob.sample_data_active),
      tap((ok) => this.locked.set(!ok)),
      catchError(() => {
        // Fail closed: treat unknown status as locked so the UI does not invite writes.
        this.locked.set(true);
        return of(false);
      }),
    );
  }

  clearAndContinue(continueUrl = '/home'): void {
    this.ledger.clearSampleData().subscribe({
      next: () => {
        this.locked.set(false);
        void this.router.navigateByUrl(continueUrl);
      },
    });
  }

  goHome(): void {
    this.locked.set(false);
    void this.router.navigateByUrl('/home');
  }
}
