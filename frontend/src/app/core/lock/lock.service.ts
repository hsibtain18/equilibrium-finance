import { Injectable, effect, inject, signal } from '@angular/core';

import { AuthService } from '../auth/auth.service';

const HASH_KEY = 'eq_lock_hash';
const SALT_KEY = 'eq_lock_salt';
/** Locks again when the app was in the background for longer than this. */
const IDLE_LOCK_MS = 30_000;

async function digest(pin: string, salt: string): Promise<string> {
  const data = new TextEncoder().encode(`${salt}:${pin}`);
  const buf = await crypto.subtle.digest('SHA-256', data);
  return Array.from(new Uint8Array(buf), (b) => b.toString(16).padStart(2, '0')).join('');
}

/**
 * Optional app lock. The PIN never leaves the device: only a salted SHA-256 is stored in
 * localStorage. It is a privacy screen for a shared phone, not a replacement for sign-in.
 */
@Injectable({ providedIn: 'root' })
export class LockService {
  private readonly auth = inject(AuthService);

  readonly enabled = signal(!!localStorage.getItem(HASH_KEY));
  /** Start locked on a cold open when a PIN is set and the user is signed in. */
  readonly locked = signal(this.enabled() && this.auth.isAuthenticated());
  private hiddenAt: number | null = null;

  constructor() {
    document.addEventListener('visibilitychange', () => {
      if (document.visibilityState === 'hidden') {
        this.hiddenAt = Date.now();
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
    localStorage.setItem(SALT_KEY, salt);
    localStorage.setItem(HASH_KEY, await digest(pin, salt));
    this.enabled.set(true);
  }

  async verify(pin: string): Promise<boolean> {
    const salt = localStorage.getItem(SALT_KEY);
    const hash = localStorage.getItem(HASH_KEY);
    if (!salt || !hash) return true;
    return (await digest(pin, salt)) === hash;
  }

  async unlock(pin: string): Promise<boolean> {
    const ok = await this.verify(pin);
    if (ok) this.locked.set(false);
    return ok;
  }

  clear(): void {
    localStorage.removeItem(HASH_KEY);
    localStorage.removeItem(SALT_KEY);
    this.enabled.set(false);
    this.locked.set(false);
  }
}
