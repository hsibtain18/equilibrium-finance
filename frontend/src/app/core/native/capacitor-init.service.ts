import { Injectable, effect, inject } from '@angular/core';
import { Router } from '@angular/router';
import { Capacitor, registerPlugin } from '@capacitor/core';
import { App } from '@capacitor/app';
import { Keyboard } from '@capacitor/keyboard';
import { Network } from '@capacitor/network';
import { SplashScreen } from '@capacitor/splash-screen';
import { StatusBar, Style } from '@capacitor/status-bar';

import { socialReturnRoute } from '../auth/app-link';
import { OfflineSyncService } from '../offline/offline-sync.service';
import { ThemeMode, ThemeService } from '../theme/theme.service';

/** Android only; see SystemBarsPlugin.java. */
const SystemBars = registerPlugin<{ setTheme(o: { dark: boolean; color: string }): Promise<void> }>('SystemBars');

@Injectable({ providedIn: 'root' })
export class CapacitorInitService {
  private readonly offline = inject(OfflineSyncService);
  private readonly router = inject(Router);
  private readonly theme = inject(ThemeService);
  private started = false;

  constructor() {
    // Follow the theme switch while the app is open.
    effect(() => {
      const mode = this.theme.mode();
      if (Capacitor.isNativePlatform()) void this.paintSystemBars(mode);
    });
  }

  private async paintSystemBars(mode: ThemeMode): Promise<void> {
    const dark = mode === 'dark';
    try {
      await StatusBar.setStyle({ style: dark ? Style.Dark : Style.Light });
      if (Capacitor.getPlatform() === 'android') {
        await SystemBars.setTheme({ dark, color: dark ? '#151817' : '#f6f5f1' });
      }
    } catch {
      // StatusBar unavailable on some simulators
    }
  }

  /** Boot native plugins when running inside Capacitor (no-op on web). */
  async init(): Promise<void> {
    if (this.started || !Capacitor.isNativePlatform()) return;
    this.started = true;

    await this.paintSystemBars(this.theme.mode());

    try {
      await SplashScreen.hide();
    } catch {
      // ignore
    }

    if (Capacitor.getPlatform() === 'ios') {
      try {
        await Keyboard.setAccessoryBarVisible({ isVisible: true });
      } catch {
        // ignore
      }
    }

    // Google sign-in comes back from the browser as a link; one that started the app is kept for us.
    App.addListener('appUrlOpen', ({ url }) => {
      const route = socialReturnRoute(url);
      if (route) void this.router.navigateByUrl(route);
    });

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

    App.addListener('appStateChange', ({ isActive }) => {
      if (isActive && navigator.onLine) this.offline.syncNow().subscribe();
    });

    this.offline.startAutoSync();
  }
}
