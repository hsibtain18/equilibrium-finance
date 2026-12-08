import { Injectable, inject } from '@angular/core';
import { Router } from '@angular/router';
import { Capacitor } from '@capacitor/core';
import { App } from '@capacitor/app';
import { Keyboard } from '@capacitor/keyboard';
import { Network } from '@capacitor/network';
import { SplashScreen } from '@capacitor/splash-screen';
import { StatusBar, Style } from '@capacitor/status-bar';

import { OfflineSyncService } from '../offline/offline-sync.service';
import { ThemeService } from '../theme/theme.service';

@Injectable({ providedIn: 'root' })
export class CapacitorInitService {
  private readonly offline = inject(OfflineSyncService);
  private readonly router = inject(Router);
  private readonly theme = inject(ThemeService);
  private started = false;

  /** Boot native plugins when running inside Capacitor (no-op on web). */
  async init(): Promise<void> {
    if (this.started || !Capacitor.isNativePlatform()) return;
    this.started = true;

    try {
      const dark = this.theme.mode() === 'dark';
      await StatusBar.setStyle({ style: dark ? Style.Dark : Style.Light });
      if (Capacitor.getPlatform() === 'android') {
        await StatusBar.setBackgroundColor({ color: dark ? '#111317' : '#f7f9ff' });
      }
    } catch {
      // StatusBar unavailable on some simulators
    }

    try {
      await SplashScreen.hide();
    } catch {
      // ignore
    }

    try {
      await Keyboard.setAccessoryBarVisible({ isVisible: true });
    } catch {
      // Keyboard accessory bar is iOS-only
    }

    App.addListener('backButton', ({ canGoBack }) => {
      if (canGoBack) {
        window.history.back();
        return;
      }
      if (this.router.url !== '/home' && this.router.url !== '/auth/login') {
        void this.router.navigateByUrl('/home');
        return;
      }
      void App.exitApp();
    });

    Network.addListener('networkStatusChange', (status) => {
      if (status.connected) {
        this.offline.syncNow().subscribe();
      }
    });

    this.offline.startAutoSync();
  }
}
