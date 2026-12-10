import { Component, OnInit, inject } from '@angular/core';
import { RouterLink, RouterLinkActive, RouterOutlet } from '@angular/router';
import {
  IonFab,
  IonFabButton,
  IonIcon,
  IonLabel,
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

import { OfflineSyncService } from '../../core/offline/offline-sync.service';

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
  ],
  templateUrl: './shell.component.html',
  styleUrl: './shell.component.scss',
})
export class ShellComponent implements OnInit {
  private readonly offline = inject(OfflineSyncService);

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
}
