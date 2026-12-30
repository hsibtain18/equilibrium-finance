import { Injectable, inject, signal } from '@angular/core';
import { Router } from '@angular/router';
import { firstValueFrom } from 'rxjs';

import { ConfirmService } from '../../shared/confirm/confirm.service';
import { PlanKind, PlanStatus } from '../api/ledger.models';
import { LedgerService } from '../api/ledger.service';
import { t } from '../i18n/t';

/** The same sentences the server refuses with (backend services/plan.py). */
export function limitMessage(kind: PlanKind | 'reports', limit: number): string {
  switch (kind) {
    case 'trips':
      return t('The free plan has {0} active trips or groups at a time. Settle or delete one to add another.', limit);
    case 'recurring':
      return t('The free plan has {0} active repeating payments. Pause or delete one to add another.', limit);
    case 'budgets':
      return t('The free plan has {0} category budgets a month. Remove one to add another.', limit);
    case 'goals':
      return t('The free plan has {0} savings goals. Delete one to add another.', limit);
    case 'reminders':
      return t('You have sent all {0} free reminders this month. WhatsApp messages are still free.', limit);
    case 'reports':
      return t('The free plan shows the last {0} months of reports. Older entries are still in Transactions.', limit);
  }
}

/**
 * What the free plan allows. The server enforces it; this lets screens say so before anything is typed.
 * With an older server, or before it answers, nothing is limited here.
 */
@Injectable({ providedIn: 'root' })
export class PlanService {
  private readonly ledger = inject(LedgerService);
  private readonly confirm = inject(ConfirmService);
  private readonly router = inject(Router);

  readonly status = signal<PlanStatus | null>(null);
  private open: Promise<void> | null = null;

  load(): void {
    void this.refresh();
  }

  async refresh(): Promise<void> {
    try {
      this.status.set(await firstValueFrom(this.ledger.getPlan()));
    } catch {
      this.status.set(null); // offline or an older server: the server still has the last word
    }
  }

  limit(kind: PlanKind | 'report_months'): number | null {
    return this.status()?.limits[kind] ?? null;
  }

  full(kind: PlanKind, used = this.status()?.used[kind] ?? 0): boolean {
    const limit = this.limit(kind);
    return limit !== null && used >= limit;
  }

  /**
   * True when one more fits. Otherwise shows the popup. Checks with the server again before refusing,
   * because something may have been settled or deleted on another screen.
   */
  async allows(kind: PlanKind, used?: number): Promise<boolean> {
    if (!this.full(kind, used)) return true;
    await this.refresh();
    if (!this.full(kind, used)) return true;
    void this.explain(limitMessage(kind, this.limit(kind)!));
    return false;
  }

  /** Shows the popup once, however many callers ask. */
  explain(message: string): Promise<void> {
    this.open ??= this.ask(message).finally(() => (this.open = null));
    return this.open;
  }

  private async ask(message: string): Promise<void> {
    const status = this.status();
    // Plus is only mentioned while there is a free plan to move up from (the AI allowance always applies).
    const offer = !status || (status.enabled && status.plan !== 'plus');
    const see = await this.confirm.ask({
      header: offer ? t('Free limit reached') : t('Limit reached'),
      message: offer ? `${message} ${t('USplit Plus, with higher limits, is coming soon.')}` : message,
      confirmText: offer ? t('See plans') : t('OK'),
    });
    if (see && offer) await this.router.navigateByUrl('/plan');
  }
}
