import { Component, OnInit, inject, signal } from '@angular/core';
import { ActivatedRoute, Router } from '@angular/router';

import { FALLBACK_COUNTRIES, CountryOption } from '../../../core/auth/auth.models';
import { AuthService } from '../../../core/auth/auth.service';
import { safeReturnUrl } from '../../../core/guards/return-url';
import { ThemeService } from '../../../core/theme/theme.service';
import { TPipe } from '../../../core/i18n/t.pipe';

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
  readonly country = signal(this.auth.currentUser()?.country_code ?? 'PK');
  readonly saving = signal(false);
  readonly error = signal<string | null>(null);

  ngOnInit(): void {
    this.auth.loadMe().subscribe({
      next: (user) => this.country.set(user.country_code),
      error: () => undefined,
    });
    this.auth.listCountries().subscribe({
      next: (rows) => rows.length && this.countries.set(rows),
      error: () => undefined,
    });
  }

  pickCountry(code: string): void {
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
    const next = safeReturnUrl(this.route.snapshot.queryParamMap.get('returnUrl'));
    void this.router.navigateByUrl(next, { replaceUrl: true });
  }
}
