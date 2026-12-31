import { CommonModule } from '@angular/common';
import { Component, OnInit, inject, signal } from '@angular/core';
import { FormBuilder, ReactiveFormsModule, Validators } from '@angular/forms';
import { ActivatedRoute, Router, RouterLink } from '@angular/router';

import { FALLBACK_COUNTRIES, CountryOption } from '../../../core/auth/auth.models';
import { AuthService } from '../../../core/auth/auth.service';
import { safeReturnUrl } from '../../../core/guards/return-url';
import { SocialButtonsComponent } from '../social-buttons/social-buttons.component';
import { apiErrorMessage } from '../../../core/api/api-status.service';
import { t } from '../../../core/i18n/t';
import { LanguagePickerComponent } from '../../../shared/language-picker/language-picker.component';
import { TPipe } from '../../../core/i18n/t.pipe';
import { PrivacyLinkComponent } from '../../../shared/privacy-link/privacy-link.component';

@Component({
  selector: 'app-register',
  standalone: true,
  imports: [PrivacyLinkComponent, LanguagePickerComponent, TPipe, CommonModule, ReactiveFormsModule, RouterLink, SocialButtonsComponent],
  templateUrl: './register.component.html',
  styleUrl: './register.component.scss',
})
export class RegisterComponent implements OnInit {
  private readonly fb = inject(FormBuilder);
  private readonly auth = inject(AuthService);
  private readonly router = inject(Router);
  private readonly route = inject(ActivatedRoute);

  readonly showPassword = signal(false);
  readonly submitting = signal(false);
  readonly error = signal<string | null>(null);
  /** One country per profile: it fixes the currency, the sample data and the merchant list. */
  readonly countries = signal<CountryOption[]>(FALLBACK_COUNTRIES);
  readonly country = signal('PK');

  readonly form = this.fb.nonNullable.group({
    fullName: ['', [Validators.maxLength(120)]],
    email: ['', [Validators.required, Validators.email]],
    password: ['', [Validators.required, Validators.minLength(10)]],
  });

  constructor() {
    // Invite emails link here with ?email=… so the invited address is pre-filled.
    const invited = this.route.snapshot.queryParamMap.get('email');
    if (invited && invited.length <= 254) {
      this.form.patchValue({ email: invited });
    }
    // An invite carries the inviter's country: friends must share a country and currency.
    const wantedCountry = (this.route.snapshot.queryParamMap.get('country') ?? '').toUpperCase();
    if (invited && FALLBACK_COUNTRIES.some((c) => c.code === wantedCountry)) {
      this.country.set(wantedCountry);
    }
  }

  ngOnInit(): void {
    this.auth.listCountries().subscribe({
      next: (rows) => rows.length && this.countries.set(rows),
      error: () => undefined,
    });
  }

  pickCountry(code: string): void {
    this.country.set(code);
  }

  /** An invited person lands on the friend requests waiting for them, everyone else on home. */
  private landing(): string {
    const query = this.route.snapshot.queryParamMap;
    const wanted = safeReturnUrl(query.get('returnUrl'), '');
    if (wanted) return wanted;
    return query.get('invite') ? '/friends/add?tab=requests' : '/home';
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
    const { email, password, fullName } = this.form.getRawValue();
    this.auth.register(email, password, fullName || undefined, this.country()).subscribe({
      next: ({ user }) => {
        this.submitting.set(false);
        if (user.email_verified === false) {
          void this.router.navigate(['/auth/verify'], { queryParams: { returnUrl: this.landing() } });
          return;
        }
        void this.router.navigateByUrl(this.landing());
      },
      error: (err) => {
        this.submitting.set(false);
        this.error.set(apiErrorMessage(err, t('Could not create account.')));
      },
    });
  }

  onSocialSignedIn(): void {
    this.auth.loadMe().subscribe({
      next: () => void this.router.navigateByUrl(this.landing()),
      error: () => void this.router.navigateByUrl(this.landing()),
    });
  }
}
