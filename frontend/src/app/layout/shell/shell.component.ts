import { Component, OnInit, inject, signal } from '@angular/core';
import { Router, RouterLink, RouterLinkActive, RouterOutlet } from '@angular/router';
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
  gridOutline,
  pieChartOutline,
  settingsOutline,
  walletOutline,
} from 'ionicons/icons';

import { AiAvailabilityService } from '../../core/api/ai-availability.service';
import { ApiStatusService } from '../../core/api/api-status.service';
import { TransactionPublic } from '../../core/api/ledger.models';
import { OfflineSyncService } from '../../core/offline/offline-sync.service';
import { QuickAddComponent } from '../../shared/quick-add/quick-add.component';

addIcons({
  gridOutline,
  walletOutline,
  addOutline,
  pieChartOutline,
  settingsOutline,
});

interface NavItem {
  path: string;
  label: string;
  icon: string;
  exact?: boolean;
}

addIcons({
  gridOutline,
  walletOutline,
  addOutline,
  pieChartOutline,
  settingsOutline,
});

@Component({
  selector: 'app-shell',
  standalone: true,
  imports: [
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
  private readonly offline = inject(OfflineSyncService);
  private readonly router = inject(Router);
  readonly api = inject(ApiStatusService);
  readonly ai = inject(AiAvailabilityService);
  private toastTimer?: ReturnType<typeof setTimeout>;

  readonly quickOpen = signal(false);
  readonly toast = signal<{ id: string; text: string } | null>(null);

  readonly sections: { title: string; items: NavItem[] }[] = [
    {
      title: 'Overview',
      items: [
        { path: '/home', label: 'Home', icon: 'space_dashboard' },
        { path: '/transactions', label: 'Transactions', icon: 'receipt_long' },
        { path: '/accounts', label: 'Accounts', icon: 'account_balance_wallet' },
        { path: '/budgets', label: 'Budgets & activity', icon: 'donut_large' },
      ],
    },
    {
      title: 'Social',
      items: [
        { path: '/friends', label: 'Friends & IOUs', icon: 'group' },
        { path: '/groups', label: 'Trips & groups', icon: 'luggage' },
      ],
    },
    {
      title: 'Planning',
      items: [{ path: '/recurring', label: 'Recurring', icon: 'event_repeat' }],
    },
  ];

  ngOnInit(): void {
    this.offline.startAutoSync();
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
    const amount = Number(txn.amount).toLocaleString('en-PK', { maximumFractionDigits: 2 });
    this.toast.set({ id: txn.id, text: `Saved Rs ${amount}${txn.merchant ? ' · ' + txn.merchant : ''}` });
    clearTimeout(this.toastTimer);
    this.toastTimer = setTimeout(() => this.toast.set(null), 4000);
  }
}
