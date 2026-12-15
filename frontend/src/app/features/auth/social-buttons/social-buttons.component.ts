import { Component, OnInit, inject, input, output, signal } from '@angular/core';

import { SocialProviderPublic } from '../../../core/auth/auth.models';
import { AuthService } from '../../../core/auth/auth.service';

@Component({
  selector: 'app-social-buttons',
  standalone: true,
  templateUrl: './social-buttons.component.html',
  styleUrl: './social-buttons.component.scss',
})
export class SocialButtonsComponent implements OnInit {
  private readonly auth = inject(AuthService);

  /** Optional host error sink */
  readonly errorChange = output<string | null>();
  readonly signedIn = output<void>();
  readonly busy = input(false);
  /** Used only if this sign-in creates a brand-new profile (register screen). */
  readonly countryCode = input<string | undefined>(undefined);

  readonly providers = signal<SocialProviderPublic[]>([]);
  readonly loading = signal(false);
  readonly localError = signal<string | null>(null);

  ngOnInit(): void {
    this.auth.listSocialProviders().subscribe({
      next: (rows) => this.providers.set(rows),
      error: () => this.providers.set([]),
    });
  }

  continueWith(provider: SocialProviderPublic): void {
    if (this.loading() || this.busy()) return;
    this.localError.set(null);
    this.errorChange.emit(null);
    if (provider.provider_key !== 'google') {
      const message = `${provider.display_name} sign-in is not wired yet`;
      this.localError.set(message);
      this.errorChange.emit(message);
      return;
    }
    this.loading.set(true);
    this.go(this.auth.socialStartUrl(provider.provider_key, this.countryCode()));
  }

  /** Full navigation so the API can redirect to Google. */
  protected go(url: string): void {
    window.location.assign(url);
  }
}
