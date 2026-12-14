import { Component, OnInit, inject, input, output, signal } from '@angular/core';

import { SocialProviderPublic } from '../../../core/auth/auth.models';
import { AuthService } from '../../../core/auth/auth.service';
import { requestGoogleIdToken } from '../../../core/auth/google-identity';
import { apiErrorMessage } from '../../../core/api/api-status.service';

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

  async continueWith(provider: SocialProviderPublic): Promise<void> {
    if (this.loading() || this.busy()) return;
    this.loading.set(true);
    this.localError.set(null);
    this.errorChange.emit(null);

    try {
      let idToken: string;
      if (provider.provider_key === 'google') {
        idToken = await requestGoogleIdToken(provider.client_id);
      } else {
        throw new Error(`${provider.display_name} sign-in is not wired yet`);
      }

      this.auth.socialLogin(provider.provider_key, idToken, this.countryCode()).subscribe({
        next: () => {
          this.loading.set(false);
          this.signedIn.emit();
        },
        error: (err) => {
          this.loading.set(false);
          const message = apiErrorMessage(err, `Could not sign in with ${provider.display_name}`);
          this.localError.set(message);
          this.errorChange.emit(message);
        },
      });
    } catch (err) {
      this.loading.set(false);
      const message = err instanceof Error ? err.message : 'Social sign-in failed';
      this.localError.set(message);
      this.errorChange.emit(message);
    }
  }
}
