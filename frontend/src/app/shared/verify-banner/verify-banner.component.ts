import { Component, inject } from '@angular/core';
import { Router, RouterLink } from '@angular/router';

import { AuthService } from '../../core/auth/auth.service';
import { TPipe } from '../../core/i18n/t.pipe';

/** Shown on Home and Friends until a new sign-up confirms its email. */
@Component({
  selector: 'app-verify-banner',
  standalone: true,
  imports: [TPipe, RouterLink],
  template: `
    @if (auth.currentUser()?.email_verified === false) {
      <aside class="banner" role="status">
        <span class="material-symbols-outlined" aria-hidden="true">mark_email_unread</span>
        <p>
          <strong>{{ 'Confirm your email' | t }}</strong>
          {{ 'You need this to connect with friends.' | t }}
        </p>
        <a routerLink="/auth/verify" [queryParams]="{ returnUrl: router.url }">{{ 'Confirm' | t }}</a>
      </aside>
    }
  `,
  styles: `
    .banner {
      display: flex;
      align-items: center;
      gap: 0.7rem;
      margin-bottom: 0.9rem;
      padding: 0.75rem 0.9rem;
      border-radius: var(--eq-radius-xl);
      background: color-mix(in srgb, var(--eq-primary-container) 16%, var(--eq-surface-container-low));
      color: var(--eq-on-surface);
    }

    .material-symbols-outlined {
      color: var(--eq-primary);
    }

    p {
      flex: 1;
      margin: 0;
      font-size: 12px;
      color: var(--eq-on-surface-variant);
    }

    strong {
      display: block;
      font-size: 13px;
      color: var(--eq-on-surface);
    }

    a {
      flex: none;
      display: inline-flex;
      align-items: center;
      min-height: 40px;
      padding: 0 0.9rem;
      border-radius: 999px;
      background: var(--eq-primary-container);
      color: #fff;
      font-size: 12px;
      font-weight: 600;
      text-decoration: none;
    }
  `,
})
export class VerifyBannerComponent {
  protected readonly auth = inject(AuthService);
  protected readonly router = inject(Router);
}
