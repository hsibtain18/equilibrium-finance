import { Component, OnInit, inject, input, output, signal } from '@angular/core';

import { markSocialStart } from '../../../core/auth/app-link';
import { SocialProviderPublic } from '../../../core/auth/auth.models';
import { AuthService } from '../../../core/auth/auth.service';
import { t } from '../../../core/i18n/t';
import { TPipe } from '../../../core/i18n/t.pipe';

@Component({
  selector: 'app-social-buttons',
  standalone: true,
  imports: [TPipe],
  templateUrl: './social-buttons.component.html',
  styleUrl: './social-buttons.component.scss',
  host: {
    '(document:visibilitychange)': 'onReturn()',
    '(window:pageshow)': 'onReturn()',
  },
})
export class SocialButtonsComponent implements OnInit {
  private readonly auth = inject(AuthService);

  /** Optional host error sink */
  readonly errorChange = output<string | null>();
  readonly signedIn = output<void>();
  readonly busy = input(false);
  /** Used only if this sign-in creates a brand-new profile (register screen). */
  readonly countryCode = input<string | undefined>(undefined);

  /** Shown at once. Waiting for the provider list hides the button while Render wakes. */
  private static readonly google: SocialProviderPublic = {
    provider_key: 'google',
    display_name: 'Google',
    icon: 'google',
    sort_order: 0,
  };

  readonly providers = signal<SocialProviderPublic[]>([SocialButtonsComponent.google]);
  readonly loading = signal(false);
  readonly localError = signal<string | null>(null);

  ngOnInit(): void {
    this.auth.wake();
    this.auth.listSocialProviders().subscribe({
      next: (rows) => this.providers.set(rows),
      error: () => undefined,
    });
  }

  continueWith(provider: SocialProviderPublic): void {
    if (this.loading() || this.busy()) return;
    this.localError.set(null);
    this.errorChange.emit(null);
    if (provider.provider_key !== 'google') {
      const message = t('{0} sign-in is not wired yet', provider.display_name);
      this.localError.set(message);
      this.errorChange.emit(message);
      return;
    }
    this.loading.set(true);
    markSocialStart();
    this.go(this.auth.socialStartUrl(provider.provider_key, this.countryCode()));
  }

  /** Back from the browser (or the Back button) without signing in: let the person try again. */
  onReturn(): void {
    if (document.visibilityState === 'visible') this.loading.set(false);
  }

  /** Full navigation so the API can redirect to Google. */
  protected go(url: string): void {
    window.location.assign(url);
  }
}
