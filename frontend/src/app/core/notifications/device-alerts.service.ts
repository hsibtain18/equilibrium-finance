import { Injectable, effect, inject, signal } from '@angular/core';
import { Capacitor } from '@capacitor/core';
import { LocalNotifications } from '@capacitor/local-notifications';
import { firstValueFrom, merge } from 'rxjs';
import { debounceTime } from 'rxjs/operators';

import { CurrencyService } from '../currency/currency.service';
import { ApiStatusService } from '../api/api-status.service';
import { LedgerService } from '../api/ledger.service';
import { AuthService } from '../auth/auth.service';
import { billReminders, notificationId } from './bill-reminders';

/**
 * Alerts raised by the phone itself: bill reminders are booked ahead of time, and budget
 * warnings show when the app learns of them. Nothing arrives from a server while the app is closed.
 */
@Injectable({ providedIn: 'root' })
export class DeviceAlertsService {
  private readonly ledger = inject(LedgerService);
  private readonly auth = inject(AuthService);
  private readonly status = inject(ApiStatusService);
  private readonly cur = inject(CurrencyService);
  private started = false;

  readonly supported = Capacitor.isNativePlatform();
  readonly enabled = signal(false);

  constructor() {
    // Signing out must not leave the previous person's reminders on the phone.
    effect(() => {
      if (!this.auth.isAuthenticated()) void this.cancelAll();
    });
  }

  start(): void {
    this.enabled.set(this.read('on') === '1');
    if (!this.supported) return;
    if (!this.started) {
      this.started = true;
      merge(this.ledger.changed, this.status.ledgerWritten)
        .pipe(debounceTime(2000))
        .subscribe(() => void this.sync());
      document.addEventListener('visibilitychange', () => {
        if (document.visibilityState === 'visible') void this.sync();
      });
    }
    void this.sync();
  }

  /** False when the phone refuses permission. */
  async enable(): Promise<boolean> {
    if (!this.supported) return false;
    const permission = await LocalNotifications.requestPermissions();
    if (permission.display !== 'granted') return false;
    this.write('on', '1');
    this.enabled.set(true);
    this.start();
    return true;
  }

  async disable(): Promise<void> {
    this.write('on', '0');
    this.enabled.set(false);
    await this.cancelAll();
  }

  async sync(): Promise<void> {
    if (!this.supported || !this.enabled() || !this.auth.isAuthenticated() || !navigator.onLine) return;
    try {
      const [rules, notices] = await Promise.all([
        firstValueFrom(this.ledger.listRecurring()),
        firstValueFrom(this.ledger.listNotifications()),
      ]);
      await this.cancelAll();
      const reminders = billReminders(rules, new Date(), (amount) => this.cur.format(amount));
      const shown = new Set((this.read('shown') ?? '').split(',').filter(Boolean));
      const warnings = notices.filter((n) => n.kind === 'budget' && !n.is_read && !shown.has(n.id));
      const notifications = [
        ...reminders.map((r) => ({ id: r.id, title: r.title, body: r.body, schedule: { at: r.at } })),
        ...warnings.map((n) => ({ id: notificationId(n.id), title: n.title, body: n.body })),
      ];
      if (notifications.length) await LocalNotifications.schedule({ notifications });
      if (warnings.length) {
        this.write('shown', [...shown, ...warnings.map((n) => n.id)].slice(-100).join(','));
      }
    } catch {
      // Offline or signed out mid-way: the next change tries again.
    }
  }

  private async cancelAll(): Promise<void> {
    if (!this.supported) return;
    try {
      const pending = await LocalNotifications.getPending();
      if (pending.notifications.length) await LocalNotifications.cancel(pending);
    } catch {
      // Nothing booked.
    }
  }

  private read(name: string): string | null {
    return localStorage.getItem(`eq_alerts_${name}_${this.auth.getUserId()}`);
  }

  private write(name: string, value: string): void {
    localStorage.setItem(`eq_alerts_${name}_${this.auth.getUserId()}`, value);
  }
}
