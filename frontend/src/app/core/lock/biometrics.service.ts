import { Injectable } from '@angular/core';
import { Capacitor } from '@capacitor/core';

/** The phone's own fingerprint or face check. Never available in a browser. */
@Injectable({ providedIn: 'root' })
export class BiometricsService {
  async available(): Promise<boolean> {
    if (!Capacitor.isNativePlatform()) return false;
    try {
      const { BiometricAuth } = await import('@aparajita/capacitor-biometric-auth');
      return (await BiometricAuth.checkBiometry()).isAvailable;
    } catch {
      return false;
    }
  }

  /** True when the phone recognised its owner; false when they cancelled or it did not. */
  async confirm(title: string, cancel: string): Promise<boolean> {
    try {
      const { BiometricAuth } = await import('@aparajita/capacitor-biometric-auth');
      await BiometricAuth.authenticate({ reason: title, androidTitle: title, cancelTitle: cancel, androidConfirmationRequired: false });
      return true;
    } catch {
      return false;
    }
  }
}
