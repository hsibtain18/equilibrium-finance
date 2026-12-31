import { Component, OnInit, computed, inject, signal } from '@angular/core';
import { NavigationEnd, Router, RouterLink, RouterLinkActive, RouterOutlet } from '@angular/router';
import { toSignal } from '@angular/core/rxjs-interop';
import { filter, map, startWith } from 'rxjs';
import {
  IonFab,
  IonFabButton,
  IonIcon,
  IonLabel,
  IonModal,
  IonTabBar,
  IonTabButton,
} from '@ionic/angular/standalone';
import { addIcons } from 'ionicons';
import {
  addOutline,
  ellipsisHorizontalOutline,
  gridOutline,
  peopleOutline,
  walletOutline,
} from 'ionicons/icons';

import { AiAvailabilityService } from '../../core/api/ai-availability.service';
import { ApiStatusService } from '../../core/api/api-status.service';
import { TransactionPublic } from '../../core/api/ledger.models';
import { OfflineDataService } from '../../core/offline/offline-data.service';
import { OfflineSyncService } from '../../core/offline/offline-sync.service';
import { QuickAddComponent } from '../../shared/quick-add/quick-add.component';
import { ToastService } from '../../shared/toast/toast.service';
import { clearApiCache } from '../../core/api/cache.interceptor';
import { CurrencyService } from '../../core/currency/currency.service';
import { DeviceAlertsService } from '../../core/notifications/device-alerts.service';
import { PushService } from '../../core/notifications/push.service';
import { t } from '../../core/i18n/t';
import { TPipe } from '../../core/i18n/t.pipe';

addIcons({
  gridOutline,
  walletOutline,
  addOutline,
  peopleOutline,
  ellipsisHorizontalOutline,
});

interface NavItem {
  path: string;
  label: string;
  icon: string;
  exact?: boolean;
}

@Component({
  selector: 'app-shell',
  standalone: true,
  imports: [
    TPipe,
    RouterOutlet,
    RouterLink,
    RouterLinkActive,
    IonTabBar,
    IonTabButton,
    IonIcon,
    IonLabel,
    IonFab,
    IonFabButton,
    IonModal,
    QuickAddComponent,
  ],
  templateUrl: './shell.component.html',
  styleUrl: './shell.component.scss',
})
export class ShellComponent implements OnInit {
  protected readonly cur = inject(CurrencyService);
  private readonly offline = inject(OfflineSyncService);
  private readonly offlineData = inject(OfflineDataService);
  private readonly router = inject(Router);
  private readonly alerts = inject(DeviceAlertsService);
  private readonly push = inject(PushService);
  /** Create/edit screens already are the "add" flow, so the floating + would only cover their fields. */
  private readonly url = toSignal(
    this.router.events.pipe(
      filter((e) => e instanceof NavigationEnd),
      map(() => this.router.url),
      startWith(this.router.url),
    ),
    { initialValue: this.router.url },
  );
  readonly showFab = computed(() => !/^\/(expenses|transfers|accounts\/new|transactions\/new|settings)/.test(this.url()));
  readonly api = inject(ApiStatusService);
  readonly ai = inject(AiAvailabilityService);
  protected readonly toasts = inject(ToastService);

  readonly quickOpen = signal(false);
  /** Pull-to-refresh: how far the user has dragged down (px), and whether a refresh is running. */
  readonly pull = signal(0);
  readonly refreshing = signal(false);
  private pullStartY: number | null = null;

  readonly sections: { title: string; items: NavItem[] }[] = [
    {
      title: t('Overview'),
      items: [
        { path: '/home', label: t('Home'), icon: 'space_dashboard' },
        { path: '/transactions', label: t('Transactions'), icon: 'receipt_long' },
        { path: '/accounts', label: t('Accounts'), icon: 'account_balance_wallet' },
        { path: '/budgets', label: t('Budgets & activity'), icon: 'donut_large' },
        { path: '/reports', label: t('Reports'), icon: 'insights' },
      ],
    },
    {
      title: t('Social'),
      items: [
        { path: '/friends', label: t('Friends & IOUs'), icon: 'group' },
        { path: '/groups', label: t('Trips & groups'), icon: 'luggage' },
      ],
    },
    {
      title: t('Planning'),
      items: [{ path: '/recurring', label: t('Recurring'), icon: 'event_repeat' }],
    },
  ];

  ngOnInit(): void {
    void this.push.start();
    this.offline.startAutoSync();
    this.offlineData.start();
    this.alerts.start();
  }

  /** Re-create the current screen so every one of its loads runs again. */
  async retryPage(): Promise<void> {
    const url = this.router.url;
    this.api.dismiss();
    await this.router.navigateByUrl('/', { skipLocationChange: true });
    await this.router.navigateByUrl(url, { replaceUrl: true });
  }

  onQuickSaved(txn: TransactionPublic): void {
    this.quickOpen.set(false);
    const amount = this.cur.format(txn.amount);
    this.toasts.show(t('Saved {0}{1}', amount, txn.merchant ? ' · ' + txn.merchant : ''), {
      action: { label: t('View'), link: ['/transactions', txn.id] },
    });
  }

  onTouchStart(ev: TouchEvent): void {
    this.pullStartY = window.scrollY <= 0 && ev.touches.length === 1 ? ev.touches[0].clientY : null;
  }

  onTouchMove(ev: TouchEvent): void {
    if (this.pullStartY === null || this.refreshing()) return;
    const dy = ev.touches[0].clientY - this.pullStartY;
    this.pull.set(dy > 0 && window.scrollY <= 0 ? Math.min(dy * 0.5, 90) : 0);
  }

  async onTouchEnd(): Promise<void> {
    const shouldRefresh = this.pull() >= 60 && !this.refreshing();
    this.pullStartY = null;
    this.pull.set(0);
    if (!shouldRefresh) return;
    this.refreshing.set(true);
    clearApiCache();
    await this.retryPage();
    this.refreshing.set(false);
  }
}
