import { Injectable, inject } from '@angular/core';
import { AlertController } from '@ionic/angular/standalone';
import { t } from '../../core/i18n/t';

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

  async ask({ header, message, confirmText = t('Confirm'), destructive = false }: ConfirmOptions): Promise<boolean> {
    const alert = await this.alerts.create({
      header,
      message,
      cssClass: 'eq-alert',
      buttons: [
        { text: t('Cancel'), role: 'cancel', cssClass: 'eq-alert-cancel' },
        { text: confirmText, role: 'confirm', cssClass: destructive ? 'eq-alert-danger' : 'eq-alert-ok' },
      ],
    });
    await alert.present();
    const { role } = await alert.onDidDismiss();
    return role === 'confirm';
  }

  /** Several labelled fields at once. Resolves null on cancel. */
  async form(header: string, fields: FormFieldSpec[], confirmText = t('Save')): Promise<Record<string, string> | null> {
    const alert = await this.alerts.create({
      header,
      cssClass: 'eq-alert',
      inputs: fields.map((f) => ({
        name: f.name,
        type: f.type ?? 'text',
        value: f.value ?? '',
        placeholder: f.label,
        attributes: { 'aria-label': f.label, ...(f.type === 'number' ? { inputmode: 'decimal' } : {}) },
      })),
      buttons: [
        { text: t('Cancel'), role: 'cancel', cssClass: 'eq-alert-cancel' },
        { text: confirmText, role: 'confirm', cssClass: 'eq-alert-ok' },
      ],
    });
    await alert.present();
    const { role, data } = await alert.onDidDismiss<{ values: Record<string, string> }>();
    if (role !== 'confirm') return null;
    return Object.fromEntries(fields.map((f) => [f.name, String(data?.values?.[f.name] ?? '').trim()]));
  }

  /** Styled replacement for window.prompt(). Resolves null on cancel. */
  async askText({ header, message, confirmText = t('Save'), value = '', placeholder, type = 'text', attributes, destructive }: TextOptions): Promise<string | null> {
    const alert = await this.alerts.create({
      header,
      message,
      cssClass: 'eq-alert',
      inputs: [{ name: 'value', type, value, placeholder, attributes: attributes ?? (type === 'number' ? { inputmode: 'decimal', min: 0 } : type === 'password' ? { inputmode: 'numeric', maxlength: 4 } : {}) }],
      buttons: [
        { text: t('Cancel'), role: 'cancel', cssClass: 'eq-alert-cancel' },
        { text: confirmText, role: 'confirm', cssClass: destructive ? 'eq-alert-danger' : 'eq-alert-ok' },
      ],
    });
    await alert.present();
    const { role, data } = await alert.onDidDismiss<{ values: { value: string } }>();
    return role === 'confirm' ? String(data?.values?.value ?? '') : null;
  }
}

export interface TextOptions {
  header: string;
  message?: string;
  confirmText?: string;
  value?: string;
  placeholder?: string;
  type?: 'text' | 'number' | 'password' | 'email';
  /** Replaces the input's default attributes. */
  attributes?: Record<string, string | number>;
  destructive?: boolean;
}

export interface FormFieldSpec {
  name: string;
  label: string;
  value?: string;
  type?: 'text' | 'number' | 'email' | 'tel';
}
