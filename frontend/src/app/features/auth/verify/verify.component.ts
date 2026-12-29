import { Component, OnInit, inject, signal } from '@angular/core';
import { FormBuilder, ReactiveFormsModule, Validators } from '@angular/forms';
import { ActivatedRoute, Router } from '@angular/router';

import { apiErrorMessage } from '../../../core/api/api-status.service';
import { AuthService } from '../../../core/auth/auth.service';
import { safeReturnUrl } from '../../../core/guards/return-url';
import { ToastService } from '../../../shared/toast/toast.service';

/** After a password sign-up: type the emailed code. It can wait, but friends need it. */
@Component({
  selector: 'app-verify',
  standalone: true,
  imports: [ReactiveFormsModule],
  template: `
    <section class="page">
      <h1>Confirm your email</h1>
      <p>We sent a 6-digit code to {{ auth.currentUser()?.email ?? 'your email' }}. It works for 15 minutes.</p>
      <form class="eq-card" [formGroup]="form" (ngSubmit)="confirm()">
        <label>
          <span>Code</span>
          <input formControlName="code" inputmode="numeric" autocomplete="one-time-code" maxlength="6" />
        </label>
        @if (error()) {
          <p class="error" role="alert">{{ error() }}</p>
        }
        <button class="eq-cta-primary" type="submit" [disabled]="busy() || form.invalid">
          {{ busy() ? 'Checking…' : 'Confirm' }}
        </button>
        <button type="button" class="link" [disabled]="busy()" (click)="resend()">Send another code</button>
      </form>
      <p>Until then you can keep your own records, but not connect with friends.</p>
      <button type="button" class="link" (click)="leave()">Do this later</button>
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
      text-align: left;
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
export class VerifyComponent implements OnInit {
  protected readonly auth = inject(AuthService);
  private readonly route = inject(ActivatedRoute);
  private readonly router = inject(Router);
  private readonly toast = inject(ToastService);

  readonly busy = signal(false);
  readonly error = signal<string | null>(null);
  readonly form = inject(FormBuilder).nonNullable.group({
    code: ['', [Validators.required, Validators.pattern(/^\s*\d{6}\s*$/)]],
  });

  ngOnInit(): void {
    if (this.auth.currentUser()) return;
    this.auth.loadMe().subscribe({
      next: (user) => user.email_verified !== false && this.leave(),
      error: () => undefined,
    });
  }

  confirm(): void {
    if (this.form.invalid || this.busy()) return;
    this.busy.set(true);
    this.error.set(null);
    this.auth.verifyEmail(this.form.controls.code.value.trim()).subscribe({
      next: () => {
        this.toast.show('Email confirmed');
        this.leave();
      },
      error: (err) => this.fail(err, 'Could not check the code.'),
    });
  }

  resend(): void {
    if (this.busy()) return;
    this.busy.set(true);
    this.error.set(null);
    this.auth.sendEmailCode().subscribe({
      next: () => {
        this.busy.set(false);
        this.form.reset();
        this.toast.show('A new code is on its way');
      },
      error: (err) => this.fail(err, 'Could not send the code.'),
    });
  }

  leave(): void {
    void this.router.navigateByUrl(safeReturnUrl(this.route.snapshot.queryParamMap.get('returnUrl')));
  }

  private fail(err: unknown, fallback: string): void {
    this.busy.set(false);
    const offline = (err as { status?: number })?.status === 0;
    this.error.set(offline ? 'This needs an internet connection.' : apiErrorMessage(err, fallback));
  }
}
