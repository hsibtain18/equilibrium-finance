import { Component, OnInit, computed, inject, signal } from '@angular/core';
import { FormBuilder, ReactiveFormsModule } from '@angular/forms';
import { RouterLink } from '@angular/router';
import { firstValueFrom } from 'rxjs';

import {
  InvitePublic,
  NotificationPublic,
  OfflineDraftPublic,
  OnboardingStatus,
  SettingsPublic,
} from '../../core/api/ledger.models';
import { LedgerService } from '../../core/api/ledger.service';
import { CountryOption, FALLBACK_COUNTRIES } from '../../core/auth/auth.models';
import { AuthService } from '../../core/auth/auth.service';
import { ThemeService } from '../../core/theme/theme.service';
import { OfflineSyncService } from '../../core/offline/offline-sync.service';
import { ConfirmService } from '../../shared/confirm/confirm.service';
import { apiErrorMessage } from '../../core/api/api-status.service';
import { CurrencyService } from '../../core/currency/currency.service';
import { LockService } from '../../core/lock/lock.service';
import { localToday } from '../../shared/date/local-date';

@Component({
  selector: 'app-settings',
  standalone: true,
  imports: [ReactiveFormsModule, RouterLink],
  templateUrl: './settings.component.html',
  styleUrl: './settings.component.scss',
})
export class SettingsComponent implements OnInit {
  protected readonly cur = inject(CurrencyService);
  private readonly fb = inject(FormBuilder);
  private readonly ledger = inject(LedgerService);
  protected readonly auth = inject(AuthService);
  private readonly offline = inject(OfflineSyncService);
  private readonly confirm = inject(ConfirmService);
  protected readonly lock = inject(LockService);
  readonly theme = inject(ThemeService);

  readonly settings = signal<SettingsPublic | null>(null);
  readonly invites = signal<InvitePublic[]>([]);
  readonly notifications = signal<NotificationPublic[]>([]);
  readonly drafts = signal<OfflineDraftPublic[]>([]);
  readonly localDrafts = signal<{ id: string; created_at: string; status: string }[]>([]);
  readonly message = signal<string | null>(null);
  readonly error = signal<string | null>(null);
  readonly editing = signal(false);
  readonly onboarding = signal<OnboardingStatus | null>(null);
  readonly countries = signal<CountryOption[]>(FALLBACK_COUNTRIES);
  readonly pickingCountry = signal(false);
  /** The country (and so the currency) can only change while the ledger is empty. */
  readonly canChangeCountry = computed(() => this.onboarding()?.is_empty === true);

  readonly unreadCount = computed(() => this.notifications().filter((n) => !n.is_read).length);

  initials(): string {
    const s = this.settings();
    const source = (s?.display_name || s?.email || '?').trim();
    return (
      source
        .split(/[\s@.]+/)
        .slice(0, 2)
        .map((p) => p[0]?.toUpperCase() ?? '')
        .join('') || '?'
    );
  }

  readonly profileForm = this.fb.nonNullable.group({
    display_name: [''],
    phone: [''],
    city: [''],
    hide_balances: [false],
  });

  ngOnInit(): void {
    this.reload();
    this.offline.startAutoSync();
  }

  reload(): void {
    this.ledger.getSettings().subscribe({
      next: (s) => {
        this.settings.set(s);
        this.profileForm.patchValue({
          display_name: s.display_name ?? '',
          phone: s.phone ?? '',
          city: s.city ?? '',
          hide_balances: s.hide_balances,
        });
      },
      error: () => this.error.set('Could not load settings'),
    });
    this.ledger.getOnboardingStatus().subscribe({ next: (o) => this.onboarding.set(o), error: () => undefined });
    this.auth.listCountries().subscribe({ next: (rows) => rows.length && this.countries.set(rows), error: () => undefined });
    this.ledger.listInvites().subscribe((i) => this.invites.set(i));
    this.ledger.listNotifications().subscribe((n) => this.notifications.set(n));
    this.ledger.listOfflineDrafts().subscribe((d) => this.drafts.set(d));
    this.offline.listLocal().subscribe((d) => this.localDrafts.set(d));
  }

  saveProfile(): void {
    const v = this.profileForm.getRawValue();
    this.ledger
      .updateSettings({
        display_name: v.display_name.trim(),
        phone: v.phone.trim(),
        city: v.city.trim(),
        hide_balances: v.hide_balances,
      })
      .subscribe({
        next: (s) => {
          this.settings.set(s);
          this.message.set('Profile saved');
          this.editing.set(false);
          this.auth.loadMe().subscribe();
        },
        error: (err) => this.error.set(apiErrorMessage(err, 'Could not save settings')),
      });
  }

  changeCountry(code: string): void {
    if (code === this.auth.currentUser()?.country_code) {
      this.pickingCountry.set(false);
      return;
    }
    this.auth.setCountry(code).subscribe({
      next: (user) => {
        this.pickingCountry.set(false);
        this.message.set(`Country set to ${user.country_name} (${user.currency_code})`);
      },
      error: (err) => this.error.set(apiErrorMessage(err, 'Could not change country')),
    });
  }

  enablePush(): void {
    this.ledger
      .registerPush(`web-${crypto.randomUUID()}`, {
        keys_json: JSON.stringify({ demo: true }),
        enabled: true,
      })
      .subscribe({
        next: () => {
          this.message.set('Push subscription saved');
          this.reload();
        },
        error: () => this.error.set('Push register failed'),
      });
  }

  async queueDraft(): Promise<void> {
    const accounts = await firstValueFrom(this.ledger.listAccounts()).catch(() => []);
    if (!accounts.length) {
      this.error.set('Add an account first');
      return;
    }
    const amount = await this.confirm.askText({
      header: 'Queue draft expense',
      message: `Saved to ${accounts[0].name} when you are back online.`,
      value: '500',
      type: 'number',
      confirmText: 'Queue',
    });
    if (!amount || Number(amount) <= 0) return;
    const payload = {
      account_id: accounts[0].id,
      amount,
      occurred_on: localToday(),
      note: 'Offline draft',
      merchant: 'Offline',
    };
    this.offline.enqueueExpenseDraft(payload).subscribe({
      next: () => {
        this.message.set('Draft saved to local device queue');
        this.reload();
      },
      error: (err) => this.error.set(err?.message ?? 'Queue failed'),
    });
  }

  pushDrafts(): void {
    this.offline.syncNow().subscribe({
      next: (res) => {
        this.message.set(
          `Synced ${res.pushed} (local ${res.local_pushed}, server queue ${res.total - res.local_pushed})`,
        );
        this.reload();
      },
      error: () => this.error.set('Push drafts failed'),
    });
  }

  markRead(id: string): void {
    this.ledger.markNotificationRead(id).subscribe({ next: () => this.reload() });
  }

  async resetFirstLogin(): Promise<void> {
    const ok = await this.confirm.ask({
      header: 'Reset to first login?',
      message: 'This clears your ledger and restarts the tutorial.',
      confirmText: 'Reset',
      destructive: true,
    });
    if (!ok) return;
    this.ledger.resetFirstLogin().subscribe({
      next: () => {
        this.message.set('Reset to first login — open Home for the tutorial');
        this.reload();
      },
      error: () => this.error.set('Could not reset first login'),
    });
  }

  /** Turn the PIN lock on (asks twice) or off (asks for the current PIN). */
  async toggleLock(): Promise<void> {
    this.error.set(null);
    if (this.lock.enabled()) {
      const pin = await this.confirm.askText({ header: 'Enter your PIN to turn the lock off', type: 'password', confirmText: 'Turn off' });
      if (pin === null) return;
      if (!(await this.lock.verify(pin))) {
        this.error.set('That PIN is not right');
        return;
      }
      this.lock.clear();
      this.message.set('App lock is off');
      return;
    }
    const first = await this.confirm.askText({ header: 'Choose a 4-digit PIN', type: 'password', confirmText: 'Next' });
    if (first === null) return;
    if (!/^\d{4}$/.test(first)) {
      this.error.set('The PIN must be exactly 4 digits');
      return;
    }
    const again = await this.confirm.askText({ header: 'Enter it again', type: 'password', confirmText: 'Turn on' });
    if (again === null) return;
    if (again !== first) {
      this.error.set('The two PINs did not match');
      return;
    }
    await this.lock.setPin(first);
    this.message.set('App lock is on. It locks after 30 seconds in the background.');
  }

  logout(): void {
    this.auth.logout();
  }
}
