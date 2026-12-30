import { Component } from '@angular/core';
import { RouterLink } from '@angular/router';
import { apiErrorMessage } from '../../core/api/api-status.service';
import { TPipe } from '../../core/i18n/t.pipe';

export function isSampleLock(err: { status?: number; error?: { detail?: unknown } } | null | undefined): boolean {
  return err?.status === 409 && /sample data/i.test(String(apiErrorMessage(err, '')));
}

@Component({
  selector: 'app-sample-banner',
  standalone: true,
  imports: [TPipe, RouterLink],
  template: `
    <aside class="banner" role="status" data-testid="sample-banner">
      <span class="material-symbols-outlined">visibility</span>
      <p>
        <strong>{{ 'Preview only' | t }}</strong>
        {{ 'Sample data is view-only. Clear it to add your own.' | t }}
      </p>
      <a routerLink="/home" [queryParams]="{ clearSample: 1 }">{{ 'Clear sample' | t }}</a>
    </aside>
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
export class SampleBannerComponent {}
