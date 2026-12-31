import { HttpClient } from '@angular/common/http';
import { Injectable, computed, inject, signal } from '@angular/core';
import { Router } from '@angular/router';
import { Capacitor } from '@capacitor/core';
import {
  Observable,
  catchError,
  finalize,
  from,
  of,
  shareReplay,
  tap,
  throwError,
  timeout,
} from 'rxjs';

import { API_BASE_URL } from '../api/api-config';
import { SecureStore } from '../native/secure-store';
import { clearAllLocalDrafts, clearLocalDraftsForUser } from '../offline/offline-db';
import { PushService } from '../notifications/push.service';
import { clearSaved } from '../offline/saved-copy';
import { CurrencyService } from '../currency/currency.service';
import {
  CountryOption,
  RegisterResponse,
  SocialProviderPublic,
  TokenResponse,
  UserPublic,
} from './auth.models';

const ACCESS_KEY = 'eq_access_token' as const;
const REFRESH_KEY = 'eq_refresh_token' as const;
const USER_ID_KEY = 'eq_user_id';

@Injectable({ providedIn: 'root' })
export class AuthService {
  private readonly http = inject(HttpClient);
  private readonly router = inject(Router);
  private readonly currency = inject(CurrencyService);
  private readonly store = inject(SecureStore);
  private readonly push = inject(PushService);

  private readonly accessToken = signal<string | null>(this.store.get(ACCESS_KEY));
  private readonly userSignal = signal<UserPublic | null>(null);
  private refreshInFlight: Observable<TokenResponse> | null = null;

  readonly isAuthenticated = computed(() => !!this.accessToken());
  readonly currentUser = this.userSignal.asReadonly();

  listSocialProviders(): Observable<SocialProviderPublic[]> {
    return this.http.get<SocialProviderPublic[]>(`${API_BASE_URL}/auth/social-providers`);
  }

  /** Render's free instance sleeps. A cheap health check starts it before sign-in. */
  wake(): void {
    const origin = API_BASE_URL.replace(/\/api\/v1\/?$/, '');
    this.http.get(`${origin}/health`).subscribe({ error: () => undefined });
  }

  forgotPassword(email: string): Observable<void> {
    return this.http.post<void>(`${API_BASE_URL}/auth/password/forgot`, { email });
  }

  resetPassword(email: string, code: string, newPassword: string): Observable<void> {
    return this.http.post<void>(`${API_BASE_URL}/auth/password/reset`, { email, code, new_password: newPassword });
  }

  sendEmailCode(): Observable<void> {
    return this.http.post<void>(`${API_BASE_URL}/auth/email/code`, {});
  }

  verifyEmail(code: string): Observable<UserPublic> {
    return this.http
      .post<UserPublic>(`${API_BASE_URL}/auth/email/verify`, { code })
      .pipe(tap((user) => this.applyUser(user)));
  }

  listCountries(): Observable<CountryOption[]> {
    return this.http.get<CountryOption[]>(`${API_BASE_URL}/auth/countries`);
  }

  /** Sent once, after sign-up, with the country and currency they chose. */
  sendWelcome(): Observable<void> {
    return this.http.post<void>(`${API_BASE_URL}/auth/welcome`, {});
  }

  /** Only allowed while the ledger is empty; afterwards the currency is fixed. */
  setCountry(countryCode: string): Observable<UserPublic> {
    return this.http
      .put<UserPublic>(`${API_BASE_URL}/auth/me/country`, { country_code: countryCode })
      .pipe(tap((user) => this.applyUser(user)));
  }

  /** Full-page redirect. Google keys stay on the API. */
  socialStartUrl(provider: string, countryCode?: string): string {
    const url = new URL(`${API_BASE_URL}/auth/social/${provider}/start`);
    if (countryCode) url.searchParams.set('country_code', countryCode);
    // Google opens in the phone's browser; this tells the API to send the person back to the app.
    if (Capacitor.isNativePlatform()) url.searchParams.set('client', 'app');
    return url.toString();
  }

  /** Trade the one-time code from /auth/social/callback for a session. */
  exchangeSocialCode(code: string): Observable<TokenResponse> {
    return this.http
      .post<TokenResponse>(`${API_BASE_URL}/auth/social/exchange`, { code })
      .pipe(tap((tokens) => this.persistTokens(tokens)));
  }

  /** `countryCode` only matters when this sign-in creates a brand-new profile. */
  socialLogin(provider: string, idToken: string, countryCode?: string): Observable<TokenResponse> {
    return this.http
      .post<TokenResponse>(`${API_BASE_URL}/auth/social/login`, {
        provider,
        id_token: idToken,
        ...(countryCode ? { country_code: countryCode } : {}),
      })
      .pipe(tap((tokens) => this.persistTokens(tokens)));
  }

  login(email: string, password: string): Observable<TokenResponse> {
    return this.http
      .post<TokenResponse>(`${API_BASE_URL}/auth/login`, { email, password })
      .pipe(tap((tokens) => this.persistTokens(tokens)));
  }

  register(
    email: string,
    password: string,
    fullName?: string,
    countryCode = 'PK',
  ): Observable<RegisterResponse> {
    return this.http
      .post<RegisterResponse>(`${API_BASE_URL}/auth/register`, {
        email,
        password,
        full_name: fullName || null,
        country_code: countryCode,
      })
      .pipe(
        tap((res) => {
          this.persistTokens(res.tokens);
          this.applyUser(res.user);
        }),
      );
  }

  refreshSession(): Observable<TokenResponse> {
    const refresh = this.store.get(REFRESH_KEY);
    if (!refresh) {
      return throwError(() => new Error('No refresh token'));
    }
    if (!this.refreshInFlight) {
      this.refreshInFlight = this.http
        .post<TokenResponse>(`${API_BASE_URL}/auth/refresh`, { refresh_token: refresh })
        .pipe(
          tap((tokens) => this.persistTokens(tokens)),
          catchError((err) => {
            this.refreshInFlight = null;
            return throwError(() => err);
          }),
          tap(() => {
            this.refreshInFlight = null;
          }),
          shareReplay(1),
        );
    }
    return this.refreshInFlight;
  }

  loadMe(): Observable<UserPublic> {
    return this.http
      .get<UserPublic>(`${API_BASE_URL}/auth/me`, {
        headers: { Authorization: `Bearer ${this.accessToken()}` },
      })
      .pipe(
        tap((user) => this.applyUser(user)),
      );
  }

  /**
   * Unsent entries stay on the phone (they are per user) unless `discardUnsent` is set, so an
   * expired session cannot lose them.
   */
  logout({ discardUnsent = false } = {}): void {
    // Stops alerts even when the server cannot be told.
    this.push.release();
    const refresh = this.store.get(REFRESH_KEY);
    const access = this.accessToken();
    const userId = this.getUserId();

    const clearLocal = () => {
      // A blocked IndexedDB open must never keep the user signed in.
      const drafts: Promise<unknown> = !discardUnsent
        ? Promise.resolve()
        : userId
          ? clearLocalDraftsForUser(userId)
          : clearAllLocalDrafts();
      const wipe$ = from(drafts).pipe(
        timeout(3000),
        catchError(() => of(null)),
      );
      wipe$.subscribe({
        complete: () => {
          this.store.remove(ACCESS_KEY);
          this.store.remove(REFRESH_KEY);
          localStorage.removeItem(USER_ID_KEY);
          clearSaved();
          Object.keys(sessionStorage)
            .filter((k) => k.startsWith('eq.home.'))
            .forEach((k) => sessionStorage.removeItem(k));
          this.accessToken.set(null);
          this.userSignal.set(null);
          this.currency.reset();
          this.refreshInFlight = null;
          void this.router.navigateByUrl('/auth/login');
        },
      });
    };

    if (!refresh && !access) {
      clearLocal();
      return;
    }

    const headers: Record<string, string> = {};
    if (access) headers['Authorization'] = `Bearer ${access}`;
    this.http
      .post(`${API_BASE_URL}/auth/logout`, { refresh_token: refresh }, { headers })
      .pipe(
        timeout(5000),
        catchError(() => of(null)),
        finalize(() => clearLocal()),
      )
      .subscribe();
  }

  getAccessToken(): string | null {
    return this.accessToken();
  }

  getRefreshToken(): string | null {
    return this.store.get(REFRESH_KEY);
  }

  getUserId(): string | null {
    const known = this.userSignal()?.id ?? localStorage.getItem(USER_ID_KEY);
    if (known) return known;
    // The profile may not have loaded yet, but the session already says who this is.
    const access = this.accessToken();
    return access ? this.readJwtSub(access) : null;
  }

  private applyUser(user: UserPublic): void {
    this.userSignal.set(user);
    localStorage.setItem(USER_ID_KEY, user.id);
    this.currency.set(user.currency_code);
  }

  private persistTokens(tokens: TokenResponse): void {
    this.store.set(ACCESS_KEY, tokens.access_token);
    this.store.set(REFRESH_KEY, tokens.refresh_token);
    this.accessToken.set(tokens.access_token);
    const sub = this.readJwtSub(tokens.access_token);
    if (sub) localStorage.setItem(USER_ID_KEY, sub);
  }

  private readJwtSub(access: string): string | null {
    try {
      const mid = access.split('.')[1];
      if (!mid) return null;
      const json = atob(mid.replace(/-/g, '+').replace(/_/g, '/'));
      const payload = JSON.parse(json) as { sub?: string };
      return payload.sub ?? null;
    } catch {
      return null;
    }
  }
}
