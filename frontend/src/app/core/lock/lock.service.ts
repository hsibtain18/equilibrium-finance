import { Injectable, effect, inject, signal } from '@angular/core';

import { AuthService } from '../auth/auth.service';
import { SecureStore } from '../native/secure-store';
import { BiometricsService } from './biometrics.service';

/** Locks again when the app was in the background for longer than this. */
const IDLE_LOCK_MS = 30_000;
const FREE_TRIES = 5;
/** Waits after the 5th, 6th, 7th… wrong PIN in a row. The one after the last wait signs out. */
const WAITS_MS = [30_000, 60_000, 5 * 60_000, 15 * 60_000, 30 * 60_000];
export const MAX_TRIES = FREE_TRIES + WAITS_MS.length;

export type PinResult = 'ok' | 'wrong' | 'wait' | 'signed-out';

async function digest(pin: string, salt: string): Promise<string> {
  const data = new TextEncoder().encode(`${salt}:${pin}`);
  const buf = await crypto.subtle.digest('SHA-256', data);
  return Array.from(new Uint8Array(buf), (b) => b.toString(16).padStart(2, '0')).join('');
}

/**
 * Optional app lock. The PIN never leaves the device: only a salted hash is kept, in the phone's
 * secure storage. It is a privacy screen for a shared phone, not a replacement for sign-in.
 */
@Injectable({ providedIn: 'root' })
export class LockService {
  private readonly auth = inject(AuthService);
  private readonly store = inject(SecureStore);
  private readonly biometrics = inject(BiometricsService);

  readonly enabled = signal(!!this.store.get('eq_lock_hash'));
  /** Start locked on a cold open when a PIN is set and the user is signed in. */
  readonly locked = signal(this.enabled() && this.auth.isAuthenticated());
  readonly biometric = signal(this.store.get('eq_lock_bio') === '1');
  /** Wrong PINs in a row. Kept across restarts, so closing the app doesn't reset it. */
  readonly fails = signal(Number(this.store.get('eq_lock_fails')) || 0);
  readonly waitUntil = signal(Number(this.store.get('eq_lock_until')) || 0);
  private hiddenAt: number | null = null;
  /** The fingerprint sheet covers the app, which must not count as leaving it. */
  private asking = false;

  constructor() {
    document.addEventListener('visibilitychange', () => {
      if (document.visibilityState === 'hidden') {
        this.hiddenAt = this.asking ? null : Date.now();
        return;
      }
      if (this.hiddenAt !== null && Date.now() - this.hiddenAt > IDLE_LOCK_MS) this.lock();
      this.hiddenAt = null;
    });
    // Signing out forgets the PIN: it protected that session's data on this device.
    effect(() => {
      if (!this.auth.isAuthenticated()) this.clear();
    });
  }

  lock(): void {
    if (this.enabled() && this.auth.isAuthenticated()) this.locked.set(true);
  }

  async setPin(pin: string): Promise<void> {
    const salt = crypto.getRandomValues(new Uint32Array(4)).join('-');
    const hash = await digest(pin, salt);
    this.store.set('eq_lock_salt', salt);
    this.store.set('eq_lock_hash', hash);
    this.forgive();
    this.enabled.set(true);
  }

  /** Every PIN entry goes through here, so wrong ones count wherever they were typed. */
  async tryPin(pin: string): Promise<PinResult> {
    const salt = this.store.get('eq_lock_salt');
    const hash = this.store.get('eq_lock_hash');
    if (!salt || !hash) return 'ok';
    if (this.waitUntil() > Date.now()) return 'wait';

    // Counted before checking, so killing the app mid-check doesn't give a free try.
    const fails = this.fails() + 1;
    this.fails.set(fails);
    this.store.set('eq_lock_fails', String(fails));
    if ((await digest(pin, salt)) === hash) {
      this.forgive();
      return 'ok';
    }
    if (fails >= MAX_TRIES) {
      this.auth.logout(); // unsent entries stay on the phone for when they sign back in
      return 'signed-out';
    }
    if (fails >= FREE_TRIES) {
      const until = Date.now() + WAITS_MS[fails - FREE_TRIES];
      this.waitUntil.set(until);
      this.store.set('eq_lock_until', String(until));
      return 'wait';
    }
    return 'wrong';
  }

  async unlock(pin: string): Promise<PinResult> {
    const result = await this.tryPin(pin);
    if (result === 'ok') this.locked.set(false);
    return result;
  }

  canUseBiometrics(): Promise<boolean> {
    return this.biometrics.available();
  }

  /** Turning it on asks for a fingerprint once, so it is known to work. */
  async setBiometric(on: boolean, title = '', cancel = ''): Promise<boolean> {
    if (on && !(await this.ask(title, cancel))) return false;
    if (on) this.store.set('eq_lock_bio', '1');
    else this.store.remove('eq_lock_bio');
    this.biometric.set(on);
    return true;
  }

  async unlockWithBiometrics(title: string, cancel: string): Promise<void> {
    if (!this.biometric() || this.asking || !(await this.ask(title, cancel))) return;
    this.forgive();
    this.locked.set(false);
  }

  private async ask(title: string, cancel: string): Promise<boolean> {
    this.asking = true;
    try {
      return await this.biometrics.confirm(title, cancel);
    } finally {
      this.asking = false;
      this.hiddenAt = null;
    }
  }

  private forgive(): void {
    this.fails.set(0);
    this.waitUntil.set(0);
    this.store.remove('eq_lock_fails');
    this.store.remove('eq_lock_until');
  }

  clear(): void {
    this.store.remove('eq_lock_hash');
    this.store.remove('eq_lock_salt');
    this.store.remove('eq_lock_bio');
    this.forgive();
    this.biometric.set(false);
    this.enabled.set(false);
    this.locked.set(false);
  }
}
