import { Component, HostListener, inject, signal } from '@angular/core';

import { AuthService } from '../../core/auth/auth.service';
import { LockService } from '../../core/lock/lock.service';

const PIN_LENGTH = 4;

/** Full-screen PIN pad shown over the app while it is locked. */
@Component({
  selector: 'app-lock-screen',
  standalone: true,
  template: `
    <div class="lock" role="dialog" aria-modal="true" aria-label="App locked">
      <span class="material-symbols-outlined shield" aria-hidden="true">lock</span>
      <h1>Enter your PIN</h1>
      <div class="dots" [class.shake]="wrong()" aria-hidden="true">
        @for (i of slots; track i) {
          <span [class.on]="i < pin().length"></span>
        }
      </div>
      <p class="msg" role="status">{{ wrong() ? 'Wrong PIN, try again' : '' }}</p>
      <div class="pad">
        @for (d of keys; track d) {
          <button type="button" (click)="press(d)">{{ d }}</button>
        }
        <button type="button" class="ghost" (click)="signOut()" aria-label="Forgot PIN, sign out">
          <span class="material-symbols-outlined">logout</span>
        </button>
        <button type="button" (click)="press('0')">0</button>
        <button type="button" class="ghost" (click)="back()" aria-label="Delete">
          <span class="material-symbols-outlined">backspace</span>
        </button>
      </div>
      <p class="hint">Forgot it? Sign out and sign back in.</p>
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
    .hint { margin: 0.5rem 0 0; font-size: 12px; color: var(--eq-on-surface-variant); }
    @media (prefers-reduced-motion: reduce) { .shake { animation: none; } }
  `,
})
export class LockScreenComponent {
  private readonly lock = inject(LockService);
  private readonly auth = inject(AuthService);

  readonly pin = signal('');
  readonly wrong = signal(false);
  readonly slots = Array.from({ length: PIN_LENGTH }, (_, i) => i);
  readonly keys = ['1', '2', '3', '4', '5', '6', '7', '8', '9'];

  @HostListener('window:keydown', ['$event'])
  onKey(e: KeyboardEvent): void {
    if (/^\d$/.test(e.key)) this.press(e.key);
    else if (e.key === 'Backspace') this.back();
  }

  press(digit: string): void {
    if (this.pin().length >= PIN_LENGTH) return;
    this.wrong.set(false);
    this.pin.update((p) => p + digit);
    if (this.pin().length === PIN_LENGTH) void this.submit();
  }

  back(): void {
    this.pin.update((p) => p.slice(0, -1));
  }

  signOut(): void {
    this.auth.logout();
  }

  private async submit(): Promise<void> {
    const ok = await this.lock.unlock(this.pin());
    if (!ok) {
      this.wrong.set(true);
      this.pin.set('');
    }
  }
}
