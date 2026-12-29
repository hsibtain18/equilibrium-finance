import { Injectable, InjectionToken, inject } from '@angular/core';
import { Capacitor } from '@capacitor/core';

/** Where secrets live in the installed app. Null in a browser, which has nothing better than localStorage. */
export interface SecretBackend {
  getItem(key: string): Promise<string | null>;
  setItem(key: string, value: string): Promise<void>;
  removeItem(key: string): Promise<void>;
}

export const SECRET_BACKEND = new InjectionToken<() => Promise<SecretBackend | null>>('SECRET_BACKEND', {
  providedIn: 'root',
  factory: () => async () => {
    if (!Capacitor.isNativePlatform()) return null;
    const { SecureStorage } = await import('@aparajita/capacitor-secure-storage');
    // Not returned as it is: a plugin proxy answers to any name, `then` included, so a promise would hang on it.
    return {
      getItem: (k: string) => SecureStorage.getItem(k),
      setItem: (k: string, v: string) => SecureStorage.setItem(k, v),
      removeItem: (k: string) => SecureStorage.removeItem(k),
    };
  },
});

export const SECRET_KEYS = [
  'eq_access_token',
  'eq_refresh_token',
  'eq_lock_hash',
  'eq_lock_salt',
  'eq_lock_fails',
  'eq_lock_until',
  'eq_lock_bio',
] as const;
export type SecretKey = (typeof SECRET_KEYS)[number];

/** An iPhone's keychain outlives the app; localStorage does not, so its absence means a fresh install. */
const INSTALLED_KEY = 'eq_installed';
const LOAD_TIMEOUT_MS = 4000;

/**
 * Sign-in tokens and the PIN hash, encrypted by the Android Keystore or iOS keychain. Read once at
 * start-up, then answered from memory so callers stay synchronous.
 */
@Injectable({ providedIn: 'root' })
export class SecureStore {
  private readonly connect = inject(SECRET_BACKEND);
  private backend: SecretBackend | null = null;
  private readonly memory = new Map<SecretKey, string>();
  /** Writes run one after another, so the newest value always wins. */
  private queue: Promise<unknown> = Promise.resolve();

  /** Runs before the first screen. Never rejects: at worst the person signs in again. */
  async load(): Promise<void> {
    try {
      this.backend = await this.connect();
      if (!this.backend) return;
      let timer: ReturnType<typeof setTimeout> | undefined;
      const late = new Promise<never>((_, reject) => {
        timer = setTimeout(() => reject(new Error('Secure storage did not answer')), LOAD_TIMEOUT_MS);
      });
      await Promise.race([this.read(this.backend), late]).finally(() => clearTimeout(timer));
    } catch (err) {
      console.error('Secure storage is unavailable', err);
    }
  }

  private async read(backend: SecretBackend): Promise<void> {
    const legacy = SECRET_KEYS.filter((k) => localStorage.getItem(k) !== null);
    const fresh = !localStorage.getItem(INSTALLED_KEY) && !legacy.length;
    for (const key of SECRET_KEYS) {
      if (fresh) {
        await backend.removeItem(key);
        continue;
      }
      // Versions before this one kept these in localStorage: move them over.
      const old = localStorage.getItem(key);
      if (old !== null) {
        this.memory.set(key, old);
        await backend.setItem(key, old);
        localStorage.removeItem(key);
        continue;
      }
      const value = await backend.getItem(key);
      if (value !== null) this.memory.set(key, value);
    }
    localStorage.setItem(INSTALLED_KEY, '1');
  }

  get(key: SecretKey): string | null {
    return this.backend ? (this.memory.get(key) ?? null) : localStorage.getItem(key);
  }

  set(key: SecretKey, value: string): void {
    if (!this.backend) {
      localStorage.setItem(key, value);
      return;
    }
    this.memory.set(key, value);
    localStorage.removeItem(key);
    this.enqueue((b) => b.setItem(key, value));
  }

  remove(key: SecretKey): void {
    localStorage.removeItem(key);
    this.memory.delete(key);
    this.enqueue((b) => b.removeItem(key));
  }

  /** Resolves when everything written so far has been saved. */
  async settled(): Promise<void> {
    await this.queue;
  }

  private enqueue(write: (b: SecretBackend) => Promise<unknown>): void {
    const backend = this.backend;
    if (!backend) return;
    this.queue = this.queue.then(() => write(backend)).catch((err) => console.error('Could not save a secret', err));
  }
}
