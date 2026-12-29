import { Component, inject, signal } from '@angular/core';
import { FormBuilder, ReactiveFormsModule, Validators } from '@angular/forms';
import { ActivatedRoute, Router, RouterLink } from '@angular/router';

import { apiErrorMessage } from '../../../core/api/api-status.service';
import { AuthService } from '../../../core/auth/auth.service';
import { ToastService } from '../../../shared/toast/toast.service';
import { t } from '../../../core/i18n/t';
import { TPipe } from '../../../core/i18n/t.pipe';

/** Forgot password: ask for a code by email, then type it with a new password. */
@Component({
  selector: 'app-forgot',
  standalone: true,
  imports: [TPipe, ReactiveFormsModule, RouterLink],
  template: `
    <section class="page">
      <h1>{{ 'Reset password' | t }}</h1>
      @if (step() === 'email') {
        <p>{{ 'Enter your email and we\\'ll send you a 6-digit code.' | t }}</p>
        <form class="eq-card" [formGroup]="emailForm" (ngSubmit)="sendCode()">
          <label>
            <span>{{ 'Email address' | t }}</span>
            <input formControlName="email" type="email" autocomplete="email" placeholder="name@example.com" />
          </label>
          @if (error()) {
            <p class="error" role="alert">{{ error() }}</p>
          }
          <button class="eq-cta-primary" type="submit" [disabled]="busy() || emailForm.invalid">
            {{ busy() ? ('Sending…' | t) : ('Send code' | t) }}
          </button>
        </form>
      } @else {
        <p>{{ 'If {0} has an account, a code is on its way. It works for 15 minutes.' | t: emailForm.controls.email.value }}</p>
        <form class="eq-card" [formGroup]="resetForm" (ngSubmit)="reset()">
          <label>
            <span>{{ 'Code' | t }}</span>
            <input formControlName="code" inputmode="numeric" autocomplete="one-time-code" maxlength="6" />
          </label>
          <label>
            <span>{{ 'New password (at least 10 characters)' | t }}</span>
            <input formControlName="password" type="password" autocomplete="new-password" />
          </label>
          @if (error()) {
            <p class="error" role="alert">{{ error() }}</p>
          }
          <button class="eq-cta-primary" type="submit" [disabled]="busy() || resetForm.invalid">
            {{ busy() ? ('Saving…' | t) : ('Set new password' | t) }}
          </button>
          <button type="button" class="link" (click)="step.set('email')">{{ 'Send another code' | t }}</button>
        </form>
      }
      <a routerLink="/auth/login">{{ 'Back to sign in' | t }}</a>
    </section>
  `,
  styles: `
    .page {
      max-width: 420px;
      margin: 0 auto;
      padding: calc(2rem + env(safe-area-inset-top)) var(--eq-margin, 16px);
      display: grid;
      gap: 1rem;
      text-align: center;
    }
    h1 {
      margin: 0;
      font-size: 24px;
    }
    p {
      margin: 0;
      color: var(--eq-on-surface-variant);
    }
    form {
      display: grid;
      gap: 0.85rem;
      padding: 1rem;
      text-align: start;
    }
    label {
      display: grid;
      gap: 0.35rem;
      font-size: 13px;
      font-weight: 600;
    }
    input {
      min-height: 46px;
      padding: 0 0.85rem;
      border-radius: 12px;
      border: var(--eq-border);
      background: var(--eq-surface-container-high);
      color: var(--eq-on-surface);
      font: inherit;
      font-size: 16px;
    }
    .error {
      color: var(--eq-error);
    }
    .link {
      justify-self: center;
      border: 0;
      background: transparent;
      color: var(--eq-primary);
      font: inherit;
      min-height: 40px;
    }
    a {
      color: var(--eq-primary);
    }
  `,
})
export class ForgotComponent {
  private readonly fb = inject(FormBuilder);
  private readonly auth = inject(AuthService);
  private readonly router = inject(Router);
  private readonly toast = inject(ToastService);

  readonly step = signal<'email' | 'code'>('email');
  readonly busy = signal(false);
  readonly error = signal<string | null>(null);

  readonly emailForm = this.fb.nonNullable.group({
    email: [inject(ActivatedRoute).snapshot.queryParamMap.get('email') ?? '', [Validators.required, Validators.email]],
  });
  readonly resetForm = this.fb.nonNullable.group({
    code: ['', [Validators.required, Validators.pattern(/^\s*\d{6}\s*$/)]],
    password: ['', [Validators.required, Validators.minLength(10)]],
  });

  sendCode(): void {
    if (this.emailForm.invalid || this.busy()) return;
    this.busy.set(true);
    this.error.set(null);
    this.auth.forgotPassword(this.emailForm.controls.email.value).subscribe({
      next: () => {
        this.busy.set(false);
        this.resetForm.reset();
        this.step.set('code');
      },
      error: (err) => this.fail(err, t('Could not send the code.')),
    });
  }

  reset(): void {
    if (this.resetForm.invalid || this.busy()) return;
    this.busy.set(true);
    this.error.set(null);
    const { code, password } = this.resetForm.getRawValue();
    this.auth.resetPassword(this.emailForm.controls.email.value, code.trim(), password).subscribe({
      next: () => {
        this.toast.show(t('Password changed. Sign in with the new one.'));
        void this.router.navigateByUrl('/auth/login');
      },
      error: (err) => this.fail(err, t('Could not change the password.')),
    });
  }

  private fail(err: unknown, fallback: string): void {
    this.busy.set(false);
    const status = (err as { status?: number })?.status;
    if (status === 0) this.error.set(t('This needs an internet connection.'));
    else if (status === 404) this.error.set(t('The server needs to be updated before this works.'));
    else this.error.set(apiErrorMessage(err, fallback));
  }
}
