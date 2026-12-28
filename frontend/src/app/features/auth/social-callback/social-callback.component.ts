import { Component, OnInit, inject, signal } from '@angular/core';
import { ActivatedRoute, Router, RouterLink } from '@angular/router';

import { AuthService } from '../../../core/auth/auth.service';
import { safeReturnUrl } from '../../../core/guards/return-url';
import { apiErrorMessage } from '../../../core/api/api-status.service';

@Component({
  selector: 'app-social-callback',
  standalone: true,
  imports: [RouterLink],
  template: `
    <section class="wait">
      @if (error()) {
        <p class="error">{{ error() }}</p>
        <a routerLink="/auth/login">Back to sign in</a>
      } @else {
        <p>Signing you in…</p>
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
      this.error.set('Google sign-in did not return a code.');
      return;
    }
    this.auth.exchangeSocialCode(code).subscribe({
      next: () => {
        this.auth.loadMe().subscribe({
          next: () => {
            const next = safeReturnUrl(this.route.snapshot.queryParamMap.get('returnUrl'));
            const fresh = this.route.snapshot.queryParamMap.get('new') === '1';
            const dest = fresh ? `/auth/setup?returnUrl=${encodeURIComponent(next)}` : next;
            void this.router.navigateByUrl(dest, { replaceUrl: true });
          },
          error: () => {
            this.auth.logout();
            this.error.set('Signed in but the session could not be verified.');
          },
        });
      },
      error: (err) => {
        this.error.set(apiErrorMessage(err, 'Google sign-in could not be finished.'));
      },
    });
  }
}
