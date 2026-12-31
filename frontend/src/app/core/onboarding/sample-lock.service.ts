import { Injectable, inject } from '@angular/core';
import { Router } from '@angular/router';
import { firstValueFrom } from 'rxjs';

import { ConfirmService } from '../../shared/confirm/confirm.service';
import { ToastService } from '../../shared/toast/toast.service';
import { LedgerService } from '../api/ledger.service';
import { t } from '../i18n/t';

/** Sample data is view-only: anything that would write explains that and offers to clear it. */
@Injectable({ providedIn: 'root' })
export class SampleLockService {
  private readonly ledger = inject(LedgerService);
  private readonly router = inject(Router);
  private readonly confirm = inject(ConfirmService);
  private readonly toast = inject(ToastService);
  private open: Promise<boolean> | null = null;

  /** Shows the popup once, however many callers ask. Resolves true when the sample data was cleared. */
  explain(): Promise<boolean> {
    this.open ??= this.ask().finally(() => (this.open = null));
    return this.open;
  }

  private async ask(): Promise<boolean> {
    const clear = await this.confirm.ask({
      header: t('This is sample data'),
      message: t('You can look around, but not add or change anything yet. Clear the sample data to start your own. Only the sample entries are removed.'),
      confirmText: t('Clear sample data'),
    });
    if (!clear) return false;
    this.toast.show(t('Clearing sample data…'), { durationMs: 30_000 });
    try {
      await firstValueFrom(this.ledger.clearSampleData());
    } catch {
      this.toast.error(t('Could not clear sample data.'));
      return false;
    }
    this.toast.show(t('Sample data cleared'));
    this.ledger.changed.next();
    await this.router.navigateByUrl('/home');
    return true;
  }
}
