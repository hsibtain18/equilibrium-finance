import { CommonModule } from '@angular/common';
import { Component, inject, signal } from '@angular/core';
import { FormBuilder, ReactiveFormsModule, Validators } from '@angular/forms';
import { Router, RouterLink } from '@angular/router';
import { timeout } from 'rxjs/operators';

import { environment } from '../../../../environments/environment';
import { AuthService } from '../../../core/auth/auth.service';
import { SocialButtonsComponent } from '../social-buttons/social-buttons.component';

const DEMO_EMAIL = 'demo@equilibrium.finance';
const DEMO_PASSWORD = 'EquilibriumDemo1!';

@Component({
  selector: 'app-login',
  standalone: true,
  imports: [CommonModule, ReactiveFormsModule, RouterLink, SocialButtonsComponent],
  templateUrl: './login.component.html',
  styleUrl: './login.component.scss',
})
export class LoginComponent {
  private readonly fb = inject(FormBuilder);
  private readonly auth = inject(AuthService);
  private readonly router = inject(Router);

  readonly showPassword = signal(false);
  readonly submitting = signal(false);
  readonly error = signal<string | null>(null);

  readonly form = this.fb.nonNullable.group({
    email: [
      environment.production ? '' : DEMO_EMAIL,
      [Validators.required, Validators.email],
    ],
    password: [
      environment.production ? '' : DEMO_PASSWORD,
      [Validators.required, Validators.minLength(10)],
    ],
    remember: [true],
  });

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
    const { email, password } = this.form.getRawValue();
    this.auth
      .login(email, password)
      .pipe(timeout({ first: 25_000 }))
      .subscribe({
        next: () => {
          this.auth.loadMe().subscribe({
            next: () => {
              this.submitting.set(false);
              void this.router.navigateByUrl('/home');
            },
            error: () => {
              this.submitting.set(false);
              this.auth.logout();
              this.error.set('Signed in but session could not be verified. Try again.');
            },
          });
        },
        error: (err) => {
          this.submitting.set(false);
          if (err?.name === 'TimeoutError') {
            this.error.set('Sign-in timed out. Is the API running on port 8000?');
            return;
          }
          const detail = err?.error?.detail;
          this.error.set(
            typeof detail === 'string'
              ? detail
              : 'Could not sign in. Check email and password.',
          );
        },
      });
  }

  onSocialSignedIn(): void {
    this.auth.loadMe().subscribe({
      next: () => void this.router.navigateByUrl('/home'),
      error: () => {
        this.auth.logout();
        this.error.set('Social sign-in could not be verified.');
      },
    });
  }
}
