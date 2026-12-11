import { Injectable, inject } from '@angular/core';
import { AlertController } from '@ionic/angular/standalone';

export interface ConfirmOptions {
  header: string;
  message?: string;
  confirmText?: string;
  /** Red confirm button for actions that delete or clear data. */
  destructive?: boolean;
}

/** App-styled replacement for window.confirm(): blurred backdrop, page scroll locked. */
@Injectable({ providedIn: 'root' })
export class ConfirmService {
  private readonly alerts = inject(AlertController);

  async ask({ header, message, confirmText = 'Confirm', destructive = false }: ConfirmOptions): Promise<boolean> {
    const alert = await this.alerts.create({
      header,
      message,
      cssClass: 'eq-alert',
      buttons: [
        { text: 'Cancel', role: 'cancel', cssClass: 'eq-alert-cancel' },
        { text: confirmText, role: 'confirm', cssClass: destructive ? 'eq-alert-danger' : 'eq-alert-ok' },
      ],
    });
    await alert.present();
    const { role } = await alert.onDidDismiss();
    return role === 'confirm';
  }
}
