import { Component, OnInit, inject, signal } from '@angular/core';
import { ActivatedRoute, Router } from '@angular/router';

import { FALLBACK_COUNTRIES, CountryOption } from '../../../core/auth/auth.models';
import { AuthService } from '../../../core/auth/auth.service';
import { safeReturnUrl } from '../../../core/guards/return-url';
import { ThemeService } from '../../../core/theme/theme.service';
import { LANGUAGES, Language, chooseLanguage, language } from '../../../core/i18n/t';
import { TPipe } from '../../../core/i18n/t.pipe';

/** Changing language reloads the page; a country already tapped is kept across that. */
const PICKED_COUNTRY = 'eq_setup_country';

/** Shown once, after Google sign-in creates an account. Country fixes the currency. */
@Component({
  selector: 'app-setup',
  standalone: true,
  imports: [TPipe],
  templateUrl: './setup.component.html',
  styleUrl: './setup.component.scss',
})
export class SetupComponent implements OnInit {
  private readonly auth = inject(AuthService);
  private readonly route = inject(ActivatedRoute);
  private readonly router = inject(Router);
  readonly theme = inject(ThemeService);

  readonly countries = signal<CountryOption[]>(FALLBACK_COUNTRIES);
  readonly country = signal(sessionStorage.getItem(PICKED_COUNTRY) ?? this.auth.currentUser()?.country_code ?? 'PK');
  readonly languages = LANGUAGES;
  readonly language = language();
  readonly saving = signal(false);
  readonly error = signal<string | null>(null);

  ngOnInit(): void {
    this.auth.loadMe().subscribe({
      next: (user) => this.country.set(sessionStorage.getItem(PICKED_COUNTRY) ?? user.country_code),
      error: () => undefined,
    });
    this.auth.listCountries().subscribe({
      next: (rows) => rows.length && this.countries.set(rows),
      error: () => undefined,
    });
  }

  pickLanguage(code: Language): void {
    if (code !== this.language) chooseLanguage(code);
  }

  pickCountry(code: string): void {
    sessionStorage.setItem(PICKED_COUNTRY, code);
    this.country.set(code);
  }

  continue(): void {
    if (this.saving()) return;
    this.saving.set(true);
    this.error.set(null);
    this.auth.setCountry(this.country()).subscribe({
      next: () => this.finish(),
      error: () => this.finish(),
    });
  }

  private finish(): void {
    this.auth.sendWelcome().subscribe({
      next: () => this.leave(),
      error: () => this.leave(),
    });
  }

  private leave(): void {
    sessionStorage.removeItem(PICKED_COUNTRY);
    const next = safeReturnUrl(this.route.snapshot.queryParamMap.get('returnUrl'));
    void this.router.navigateByUrl(next, { replaceUrl: true });
  }
}
