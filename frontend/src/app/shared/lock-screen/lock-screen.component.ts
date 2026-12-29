import { Component, HostListener, OnDestroy, OnInit, computed, inject, signal } from '@angular/core';

import { AuthService } from '../../core/auth/auth.service';
import { LockService, MAX_TRIES } from '../../core/lock/lock.service';
import { t } from '../../core/i18n/t';
import { TPipe } from '../../core/i18n/t.pipe';

const PIN_LENGTH = 4;

/** Full-screen PIN pad shown over the app while it is locked. */
@Component({
  selector: 'app-lock-screen',
  standalone: true,
  imports: [TPipe],
  template: `
    <div class="lock" role="dialog" aria-modal="true" [attr.aria-label]="'App locked' | t">
      <span class="material-symbols-outlined shield" aria-hidden="true">lock</span>
      <h1>{{ 'Enter your PIN' | t }}</h1>
      <div class="dots" [class.shake]="wrong()" aria-hidden="true">
        @for (i of slots; track i) {
          <span [class.on]="i < pin().length"></span>
        }
      </div>
      <p class="msg" role="status">{{ message() }}</p>
      <div class="pad">
        @for (d of keys; track d) {
          <button type="button" [disabled]="waiting() > 0" (click)="press(d)">{{ d }}</button>
        }
        <button type="button" class="ghost" (click)="signOut()" [attr.aria-label]="'Forgot PIN, sign out' | t">
          <span class="material-symbols-outlined flip">logout</span>
        </button>
        <button type="button" [disabled]="waiting() > 0" (click)="press('0')">0</button>
        <button type="button" class="ghost" (click)="back()" [attr.aria-label]="'Delete' | t">
          <span class="material-symbols-outlined">backspace</span>
        </button>
      </div>
      @if (lock.biometric()) {
        <button type="button" class="bio" (click)="useFingerprint()">
          <span class="material-symbols-outlined" aria-hidden="true">fingerprint</span>
          {{ 'Use fingerprint' | t }}
        </button>
      }
      <p class="hint">{{ 'Forgot it? Sign out and sign back in.' | t }}</p>
    </div>
  `,
  styles: `
    .lock {
      position: fixed;
      inset: 0;
      z-index: 10000;
      display: grid;
      align-content: center;
      justify-items: center;
      gap: 0.5rem;
      padding: 1rem;
      background: var(--eq-background, #0b1220);
      color: var(--eq-on-surface, #fff);
    }
    .shield { font-size: 40px; color: var(--eq-secondary); }
    h1 { margin: 0; font-size: 20px; }
    .dots { display: flex; gap: 0.9rem; margin: 0.75rem 0 0.25rem; }
    .dots span { width: 14px; height: 14px; border-radius: 50%; border: 2px solid var(--eq-on-surface-variant); }
    .dots span.on { background: var(--eq-secondary); border-color: var(--eq-secondary); }
    .shake { animation: shake 0.3s; }
    @keyframes shake { 25% { transform: translateX(-8px); } 75% { transform: translateX(8px); } }
    .msg { min-height: 1.2em; margin: 0; color: var(--eq-error, #ff6b6b); font-size: 13px; }
    .pad { display: grid; grid-template-columns: repeat(3, 72px); gap: 0.9rem; margin-top: 0.5rem; }
    .pad button {
      height: 72px; border: 0; border-radius: 50%; font-size: 24px; cursor: pointer;
      background: var(--eq-surface-container-high); color: inherit;
    }
    .pad button:active { filter: brightness(1.2); }
    .pad .ghost { background: transparent; font-size: 20px; }
    .pad button:disabled { opacity: 0.4; cursor: default; }
    .bio {
      display: inline-flex; align-items: center; gap: 0.5rem; min-height: 44px; margin-top: 0.5rem; padding: 0 1rem;
      border: 0; background: transparent; color: var(--eq-primary); font: inherit; font-weight: 600; cursor: pointer;
    }
    .hint { margin: 0.5rem 0 0; font-size: 12px; color: var(--eq-on-surface-variant); }
    @media (prefers-reduced-motion: reduce) { .shake { animation: none; } }
  `,
})
export class LockScreenComponent implements OnInit, OnDestroy {
  protected readonly lock = inject(LockService);
  private readonly auth = inject(AuthService);

  readonly pin = signal('');
  readonly wrong = signal(false);
  readonly slots = Array.from({ length: PIN_LENGTH }, (_, i) => i);
  readonly keys = ['1', '2', '3', '4', '5', '6', '7', '8', '9'];

  private readonly now = signal(Date.now());
  private readonly clock = setInterval(() => this.now.set(Date.now()), 1000);
  /** Seconds until another PIN may be tried. */
  readonly waiting = computed(() => Math.max(0, Math.ceil((this.lock.waitUntil() - this.now()) / 1000)));

  readonly message = computed(() => {
    const wait = this.waiting();
    if (wait > 0) {
      const time = `${Math.floor(wait / 60)}:${String(wait % 60).padStart(2, '0')}`;
      return t('Too many wrong PINs. Try again in {0}', time);
    }
    if (!this.wrong()) return '';
    const left = MAX_TRIES - this.lock.fails();
    return left <= 5 ? t('Wrong PIN. {0} more and you will be signed out', left) : t('Wrong PIN, try again');
  });

  ngOnInit(): void {
    void this.useFingerprint();
  }

  ngOnDestroy(): void {
    clearInterval(this.clock);
  }

  @HostListener('window:keydown', ['$event'])
  onKey(e: KeyboardEvent): void {
    if (/^\d$/.test(e.key)) this.press(e.key);
    else if (e.key === 'Backspace') this.back();
  }

  press(digit: string): void {
    if (this.pin().length >= PIN_LENGTH || this.waiting() > 0) return;
    this.wrong.set(false);
    this.pin.update((p) => p + digit);
    if (this.pin().length === PIN_LENGTH) void this.submit();
  }

  back(): void {
    this.pin.update((p) => p.slice(0, -1));
  }

  useFingerprint(): Promise<void> {
    return this.lock.unlockWithBiometrics(t('Unlock USplit'), t('Use PIN'));
  }

  signOut(): void {
    this.auth.logout();
  }

  private async submit(): Promise<void> {
    const result = await this.lock.unlock(this.pin());
    if (result === 'ok') return;
    this.now.set(Date.now());
    this.wrong.set(true);
    this.pin.set('');
  }
}
