import { CommonModule } from '@angular/common';
import { Component, inject, signal } from '@angular/core';
import { takeUntilDestroyed } from '@angular/core/rxjs-interop';
import { FormBuilder, ReactiveFormsModule, Validators } from '@angular/forms';
import { ActivatedRoute, Router, RouterLink } from '@angular/router';
import { finalize, timeout } from 'rxjs/operators';

import { environment } from '../../../../environments/environment';
import { apiErrorMessage } from '../../../core/api/api-status.service';
import { AuthService } from '../../../core/auth/auth.service';
import { safeReturnUrl } from '../../../core/guards/return-url';
import { SocialButtonsComponent } from '../social-buttons/social-buttons.component';
import { t } from '../../../core/i18n/t';
import { LanguagePickerComponent } from '../../../shared/language-picker/language-picker.component';
import { TPipe } from '../../../core/i18n/t.pipe';
import { PrivacyLinkComponent } from '../../../shared/privacy-link/privacy-link.component';

/** A sleeping free host can take about a minute to wake, so give sign-in room before giving up. */
const SIGN_IN_TIMEOUT_MS = 75_000;
const SLOW_HINT_MS = 6_000;

const DEMO = environment.demoLogin;

@Component({
  selector: 'app-login',
  standalone: true,
  imports: [PrivacyLinkComponent, LanguagePickerComponent, TPipe, CommonModule, ReactiveFormsModule, RouterLink, SocialButtonsComponent],
  templateUrl: './login.component.html',
  styleUrl: './login.component.scss',
})
export class LoginComponent {
  private readonly fb = inject(FormBuilder);
  private readonly auth = inject(AuthService);
  private readonly router = inject(Router);
  private readonly route = inject(ActivatedRoute);

  readonly showPassword = signal(false);
  readonly submitting = signal(false);
  /** Shown when sign-in is slow, e.g. a free host that is waking up from sleep. */
  readonly slow = signal(false);
  private slowTimer: ReturnType<typeof setTimeout> | null = null;
  readonly error = signal<string | null>(null);

  constructor() {
    const messages: Record<string, string> = {
      oauth_denied: t('Google sign-in was cancelled.'),
      oauth_state: t('Google sign-in expired. Try again.'),
      oauth_failed: t('Google sign-in could not be completed.'),
      oauth_config: t('Google sign-in is not set up on the server.'),
    };
    // Watched, not read once: the Android app can return here while this screen is already open.
    this.route.queryParamMap.pipe(takeUntilDestroyed()).subscribe((params) => {
      const code = params.get('error');
      if (code && messages[code]) this.error.set(messages[code]);
    });
  }

  readonly form = this.fb.nonNullable.group({
    email: [
      DEMO?.email ?? '',
      [Validators.required, Validators.email],
    ],
    password: [
      DEMO?.password ?? '',
      [Validators.required, Validators.minLength(10)],
    ],
    remember: [true],
  });

  /** Where to go after signing in: the page an email link pointed at, otherwise home. */
  private landing(): string {
    return safeReturnUrl(this.route.snapshot.queryParamMap.get('returnUrl'));
  }

  private clearSlowHint(): void {
    if (this.slowTimer) clearTimeout(this.slowTimer);
    this.slowTimer = null;
    this.slow.set(false);
  }

  togglePassword(): void {
    this.showPassword.update((v) => !v);
  }

  submit(): void {
    if (this.form.invalid || this.submitting()) {
      this.form.markAllAsTouched();
      return;
    }
    this.submitting.set(true);
    this.error.set(null);
    this.slow.set(false);
    this.slowTimer = setTimeout(() => this.slow.set(true), SLOW_HINT_MS);
    const { email, password } = this.form.getRawValue();
    this.auth
      .login(email, password)
      .pipe(timeout({ first: SIGN_IN_TIMEOUT_MS }), finalize(() => this.clearSlowHint()))
      .subscribe({
        next: () => {
          this.auth.loadMe().subscribe({
            next: (user) => {
              this.submitting.set(false);
              if (user.email_verified === false) {
                void this.router.navigate(['/auth/verify'], { queryParams: { returnUrl: this.landing(), send: 1 } });
                return;
              }
              void this.router.navigateByUrl(this.landing());
            },
            error: () => {
              this.submitting.set(false);
              this.auth.logout();
              this.error.set(t('Signed in but session could not be verified. Try again.'));
            },
          });
        },
        error: (err) => {
          this.submitting.set(false);
          if (err?.name === 'TimeoutError') {
            this.error.set(t('Sign-in timed out. The server may be waking up. Wait a moment and try again.'));
            return;
          }
          this.error.set(apiErrorMessage(err, t('Could not sign in. Check email and password.')));
        },
      });
  }

  onSocialSignedIn(): void {
    this.auth.loadMe().subscribe({
      next: () => void this.router.navigateByUrl(this.landing()),
      error: () => {
        this.auth.logout();
        this.error.set(t('Social sign-in could not be verified.'));
      },
    });
  }
}
