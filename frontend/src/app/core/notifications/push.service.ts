import { HttpClient } from '@angular/common/http';
import { Injectable, inject } from '@angular/core';
import { Router } from '@angular/router';
import { Capacitor, registerPlugin } from '@capacitor/core';
import { PushNotifications } from '@capacitor/push-notifications';

import { API_BASE_URL } from '../api/api-config';
import { language, t } from '../i18n/t';

/** Android only; see PushSupportPlugin.java. */
const PushSupport = registerPlugin<{ isReady(): Promise<{ ready: boolean }> }>('PushSupport');

/** The server sends to this channel; see services/push.py. */
const CHANNEL_ID = 'usplit_updates';

/** The screen a tapped alert opens. Only the places the server sends people to are followed. */
export function pushRoute(data: unknown): string | null {
  const route = (data as { route?: unknown } | null | undefined)?.route;
  return typeof route === 'string' && /^\/(friends|groups)([/?]|$)/.test(route) ? route : null;
}

/** Alerts from the server: friend requests, group expenses and splits. */
@Injectable({ providedIn: 'root' })
export class PushService {
  private readonly http = inject(HttpClient);
  private readonly router = inject(Router);
  private listening = false;

  /** Run once signed in: asks for permission if needed and tells the server about this phone. */
  async start(): Promise<void> {
    try {
      if (!(await this.ready())) return;
      await this.listen();
      let { receive } = await PushNotifications.checkPermissions();
      if (receive === 'prompt' || receive === 'prompt-with-rationale') {
        ({ receive } = await PushNotifications.requestPermissions());
      }
      if (receive !== 'granted') return;
      await PushNotifications.createChannel({
        id: CHANNEL_ID,
        name: t('Friends and shared expenses'),
        importance: 4,
        visibility: 0,
      });
      await PushNotifications.register();
    } catch {
      // Alerts are extra; the app works without them.
    }
  }

  /** For sign out: drops this phone's token, so alerts stop even if the server is unreachable. */
  release(): void {
    void this.ready()
      .then((ready) => (ready ? PushNotifications.unregister() : undefined))
      .catch(() => undefined);
  }

  private async ready(): Promise<boolean> {
    if (!Capacitor.isNativePlatform() || Capacitor.getPlatform() !== 'android') return false;
    return (await PushSupport.isReady()).ready;
  }

  private async listen(): Promise<void> {
    if (this.listening) return;
    this.listening = true;
    await PushNotifications.addListener('registration', ({ value }) => this.save(value));
    await PushNotifications.addListener('pushNotificationActionPerformed', ({ notification }) => {
      const route = pushRoute(notification.data);
      if (route) void this.router.navigateByUrl(route);
    });
  }

  private save(token: string): void {
    this.http
      .post(`${API_BASE_URL}/push/register`, { endpoint: token, lang: language() })
      .subscribe({ error: () => undefined }); // sent again the next time the app opens
  }
}
