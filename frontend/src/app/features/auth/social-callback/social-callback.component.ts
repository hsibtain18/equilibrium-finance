import { Component, OnInit, inject, signal } from '@angular/core';
import { ActivatedRoute, Router, RouterLink } from '@angular/router';

import { AuthService } from '../../../core/auth/auth.service';
import { safeReturnUrl } from '../../../core/guards/return-url';
import { apiErrorMessage } from '../../../core/api/api-status.service';
import { UserPublic } from '../../../core/auth/auth.models';
import { t } from '../../../core/i18n/t';
import { TPipe } from '../../../core/i18n/t.pipe';

/** A brand-new account, even when the server does not add new=1 to the return link. */
const FRESH_ACCOUNT_MS = 10 * 60_000;

export function accountJustCreated(user: Pick<UserPublic, 'created_at'>, now = Date.now()): boolean {
  const created = Date.parse(user.created_at);
  // A clock a couple of minutes ahead of the phone still counts as this sign-in.
  return Number.isFinite(created) && created - now < 2 * 60_000 && now - created < FRESH_ACCOUNT_MS;
}

@Component({
  selector: 'app-social-callback',
  standalone: true,
  imports: [TPipe, RouterLink],
  template: `
    <section class="wait">
      @if (error()) {
        <p class="error">{{ error() }}</p>
        <a routerLink="/auth/login">{{ 'Back to sign in' | t }}</a>
      } @else {
        <p>{{ 'Signing you in…' | t }}</p>
      }
    </section>
  `,
  styles: `
    .wait {
      min-height: 100dvh;
      display: grid;
      place-items: center;
      align-content: center;
      gap: 12px;
      padding: 24px;
      text-align: center;
    }
    .error { color: #c44; }
  `,
})
export class SocialCallbackComponent implements OnInit {
  private readonly auth = inject(AuthService);
  private readonly route = inject(ActivatedRoute);
  private readonly router = inject(Router);

  readonly error = signal<string | null>(null);

  ngOnInit(): void {
    const code = this.route.snapshot.queryParamMap.get('code');
    if (!code) {
      this.error.set(t('Google sign-in did not return a code.'));
      return;
    }
    this.auth.exchangeSocialCode(code).subscribe({
      next: () => {
        this.auth.loadMe().subscribe({
          next: (user) => {
            const next = safeReturnUrl(this.route.snapshot.queryParamMap.get('returnUrl'));
            const fresh =
              this.route.snapshot.queryParamMap.get('new') === '1' || accountJustCreated(user);
            const dest = fresh ? `/auth/setup?returnUrl=${encodeURIComponent(next)}` : next;
            void this.router.navigateByUrl(dest, { replaceUrl: true });
          },
          error: () => {
            this.auth.logout();
            this.error.set(t('Signed in but the session could not be verified.'));
          },
        });
      },
      error: (err) => {
        this.error.set(apiErrorMessage(err, t('Google sign-in could not be finished.')));
      },
    });
  }
}
