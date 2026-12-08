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

  ngOnInit(): void {
    this.offline.startAutoSync();
  }
}
