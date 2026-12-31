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
import { IdentityProof, LedgerService } from '../../core/api/ledger.service';
import { clearApiCache } from '../../core/api/cache.interceptor';
import { OfflineDataService } from '../../core/offline/offline-data.service';
import { clearSaved } from '../../core/offline/saved-copy';
import { saveBinaryFile } from '../../shared/files/save-file';
import { ToastService } from '../../shared/toast/toast.service';
import { CountryOption, FALLBACK_COUNTRIES } from '../../core/auth/auth.models';
import { AuthService } from '../../core/auth/auth.service';
import { ThemeService } from '../../core/theme/theme.service';
import { OfflineSyncService } from '../../core/offline/offline-sync.service';
import { ConfirmService } from '../../shared/confirm/confirm.service';
import { apiErrorMessage } from '../../core/api/api-status.service';
import { CurrencyService } from '../../core/currency/currency.service';
import { LockService } from '../../core/lock/lock.service';
import { localToday } from '../../shared/date/local-date';
import { DeviceAlertsService } from '../../core/notifications/device-alerts.service';
import { t } from '../../core/i18n/t';
import { LanguagePickerComponent } from '../../shared/language-picker/language-picker.component';
import { FromServerPipe, TPipe } from '../../core/i18n/t.pipe';
import { PRIVACY_URL } from '../../core/api/api-config';

@Component({
  selector: 'app-settings',
  standalone: true,
  imports: [LanguagePickerComponent, TPipe, FromServerPipe, ReactiveFormsModule, RouterLink],
  templateUrl: './settings.component.html',
  styleUrl: './settings.component.scss',
})
export class SettingsComponent implements OnInit {
  protected readonly privacyUrl = PRIVACY_URL;
  protected readonly cur = inject(CurrencyService);
  private readonly fb = inject(FormBuilder);
  private readonly ledger = inject(LedgerService);
  protected readonly alerts = inject(DeviceAlertsService);
  protected readonly auth = inject(AuthService);
  private readonly offline = inject(OfflineSyncService);
  private readonly offlineData = inject(OfflineDataService);
  private readonly toast = inject(ToastService);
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
  readonly fingerprintReady = signal(false);
  /** An export, clear or delete is running. */
  readonly working = signal(false);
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
    void this.lock.canUseBiometrics().then((ready) => this.fingerprintReady.set(ready));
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
      error: () => this.error.set(t('Could not load settings')),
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
          this.message.set(t('Profile saved'));
          this.editing.set(false);
          this.auth.loadMe().subscribe();
        },
        error: (err) => this.error.set(apiErrorMessage(err, t('Could not save settings'))),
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
        this.message.set(t('Country set to {0} ({1})', user.country_name, user.currency_code));
      },
      error: (err) => this.error.set(apiErrorMessage(err, t('Could not change country'))),
    });
  }

  async toggleAlerts(): Promise<void> {
    if (this.alerts.enabled()) {
      await this.alerts.disable();
      this.message.set(t('Alerts turned off'));
    } else if (await this.alerts.enable()) {
      this.message.set(t('Alerts turned on'));
    } else {
      this.error.set(t('Allow notifications for USplit in your phone settings'));
    }
  }

  async queueDraft(): Promise<void> {
    const accounts = await firstValueFrom(this.ledger.listAccounts()).catch(() => []);
    if (!accounts.length) {
      this.error.set(t('Add an account first'));
      return;
    }
    const amount = await this.confirm.askText({
      header: t('Queue draft expense'),
      message: t('Saved to {0} when you are back online.', accounts[0].name),
      value: '500',
      type: 'number',
      confirmText: t('Queue'),
    });
    if (!amount || Number(amount) <= 0) return;
    const payload = {
      account_id: accounts[0].id,
      amount,
      occurred_on: localToday(),
      note: t('Offline draft'),
      merchant: t('Offline'),
    };
    this.offline.enqueueExpenseDraft(payload).subscribe({
      next: () => {
        this.message.set(t('Draft saved to local device queue'));
        this.reload();
      },
      error: (err) => this.error.set(err?.message ?? t('Queue failed')),
    });
  }

  pushDrafts(): void {
    this.offline.syncNow().subscribe({
      next: (res) => {
        this.message.set(
          t('Synced {0} (local {1}, server queue {2})', res.pushed, res.local_pushed, res.total - res.local_pushed),
        );
        this.reload();
      },
      error: () => this.error.set(t('Push drafts failed')),
    });
  }

  markRead(id: string): void {
    this.ledger.markNotificationRead(id).subscribe({ next: () => this.reload() });
  }

  async exportAll(): Promise<void> {
    if (this.working()) return;
    this.working.set(true);
    try {
      const zip = await firstValueFrom(this.ledger.exportAllData());
      await saveBinaryFile(zip, `usplit-data-${localToday()}.zip`);
      const unsent = this.offline.localPending();
      if (unsent) this.toast.show(t('Exported. {0} unsent on this phone {1} not in the file.', unsent, unsent === 1 ? 'is' : 'are'));
    } catch (err) {
      this.toast.error(this.dataError(err, t('Could not export your data.')));
    } finally {
      this.working.set(false);
    }
  }

  async clearAll(): Promise<void> {
    const proof = await this.askIdentity(
      t('Clear all data?'),
      t('Deletes your accounts, transactions, friends, budgets and trips, including what you added to trips shared with others. Your login stays. This cannot be undone.'),
      t('Clear data'),
    );
    if (!proof) return;
    this.working.set(true);
    try {
      await firstValueFrom(this.ledger.clearAllData(proof), { defaultValue: undefined });
      // Nothing old may stay on the phone, or be sent again later.
      await firstValueFrom(this.offline.clearOnLogout(), { defaultValue: undefined });
      clearSaved();
      clearApiCache();
      Object.keys(sessionStorage)
        .filter((k) => k.startsWith('eq.home.'))
        .forEach((k) => sessionStorage.removeItem(k));
      this.offlineData.refresh();
      this.ledger.changed.next();
      this.reload();
      this.toast.show(t('All your data was cleared.'));
    } catch (err) {
      this.toast.error(this.dataError(err, t('Could not clear your data.')));
    } finally {
      this.working.set(false);
    }
  }

  async deleteAccount(): Promise<void> {
    const proof = await this.askIdentity(
      t('Delete your account?'),
      t('Deletes your login and everything in it, including what you added to trips shared with others. Export your data first if you want a copy. This cannot be undone.'),
      t('Delete account'),
    );
    if (!proof) return;
    this.working.set(true);
    try {
      await firstValueFrom(this.ledger.deleteMyAccount(proof), { defaultValue: undefined });
      this.lock.clear();
      this.toast.show(t('Your account and data were deleted.'));
      this.auth.logout({ discardUnsent: true });
    } catch (err) {
      this.toast.error(this.dataError(err, t('Could not delete your account.')));
    } finally {
      this.working.set(false);
    }
  }

  /** Password, or the email for Google-only sign-in. Null when cancelled. */
  private async askIdentity(header: string, message: string, confirmText: string): Promise<IdentityProof | null> {
    if (this.working()) return null;
    const usesPassword = this.auth.currentUser()?.has_password !== false;
    const value = await this.confirm.askText({
      header,
      message: t('{0} Type your {1} to confirm.', message, usesPassword ? 'password' : 'account email'),
      confirmText,
      type: usesPassword ? 'password' : 'email',
      placeholder: usesPassword ? t('Password') : t('Email'),
      attributes: { autocomplete: 'off', autocapitalize: 'off' },
      destructive: true,
    });
    if (!value) return null;
    return usesPassword ? { password: value } : { email: value.trim() };
  }

  private dataError(err: unknown, fallback: string): string {
    const status = (err as { status?: number })?.status;
    if (status === 0) return t('This needs an internet connection.');
    if (status === 404) return t('The server needs to be updated before this works.');
    return apiErrorMessage(err, fallback);
  }

  /** Turn the PIN lock on (asks twice) or off (asks for the current PIN). */
  async toggleLock(): Promise<void> {
    this.error.set(null);
    if (this.lock.enabled()) {
      const pin = await this.confirm.askText({ header: t('Enter your PIN to turn the lock off'), type: 'password', confirmText: t('Turn off') });
      if (pin === null) return;
      const result = await this.lock.tryPin(pin);
      if (result !== 'ok') {
        this.error.set(result === 'wait' ? t('Too many wrong PINs. Try again later.') : t('That PIN is not right'));
        return;
      }
      this.lock.clear();
      this.message.set(t('App lock is off'));
      return;
    }
    const first = await this.confirm.askText({ header: t('Choose a 4-digit PIN'), type: 'password', confirmText: t('Next') });
    if (first === null) return;
    if (!/^\d{4}$/.test(first)) {
      this.error.set(t('The PIN must be exactly 4 digits'));
      return;
    }
    const again = await this.confirm.askText({ header: t('Enter it again'), type: 'password', confirmText: t('Turn on') });
    if (again === null) return;
    if (again !== first) {
      this.error.set(t('The two PINs did not match'));
      return;
    }
    await this.lock.setPin(first);
    this.message.set(t('App lock is on. It locks after 30 seconds in the background.'));
  }

  async toggleFingerprint(): Promise<void> {
    this.error.set(null);
    const on = !this.lock.biometric();
    const done = await this.lock.setBiometric(on, t('Confirm your fingerprint'), t('Cancel'));
    if (done) this.message.set(on ? t('You can now unlock with your fingerprint') : t('Fingerprint unlock is off'));
    else this.error.set(t('Your fingerprint was not confirmed'));
  }

  async logout(): Promise<void> {
    const unsent = this.offline.localPending();
    if (unsent) {
      const ok = await this.confirm.ask({
        header: t('Sign out and lose unsent entries?'),
        message: t('{0} saved on this phone {1} not been sent yet and will be deleted.', unsent, unsent === 1 ? 'has' : 'have'),
        confirmText: t('Sign out'),
        destructive: true,
      });
      if (!ok) return;
    }
    this.auth.logout({ discardUnsent: true });
  }
}
