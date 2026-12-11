import { HttpClient } from '@angular/common/http';
import { Injectable, computed, inject, signal } from '@angular/core';
import { Router } from '@angular/router';
import { Observable, catchError, finalize, from, of, shareReplay, tap, throwError } from 'rxjs';

import { API_BASE_URL } from '../api/api-config';
import { clearAllLocalDrafts, clearLocalDraftsForUser } from '../offline/offline-db';
import { RegisterResponse, SocialProviderPublic, TokenResponse, UserPublic } from './auth.models';

const ACCESS_KEY = 'eq_access_token';
const REFRESH_KEY = 'eq_refresh_token';
const USER_ID_KEY = 'eq_user_id';

@Injectable({ providedIn: 'root' })
export class AuthService {
  private readonly http = inject(HttpClient);
  private readonly router = inject(Router);

  private readonly accessToken = signal<string | null>(localStorage.getItem(ACCESS_KEY));
  private readonly userSignal = signal<UserPublic | null>(null);
  private refreshInFlight: Observable<TokenResponse> | null = null;

  readonly isAuthenticated = computed(() => !!this.accessToken());
  readonly currentUser = this.userSignal.asReadonly();

  listSocialProviders(): Observable<SocialProviderPublic[]> {
    return this.http.get<SocialProviderPublic[]>(`${API_BASE_URL}/auth/social-providers`);
  }

  socialLogin(provider: string, idToken: string): Observable<TokenResponse> {
    return this.http
      .post<TokenResponse>(`${API_BASE_URL}/auth/social/login`, {
        provider,
        id_token: idToken,
      })
      .pipe(tap((tokens) => this.persistTokens(tokens)));
  }

  login(email: string, password: string): Observable<TokenResponse> {
    return this.http
      .post<TokenResponse>(`${API_BASE_URL}/auth/login`, { email, password })
      .pipe(tap((tokens) => this.persistTokens(tokens)));
  }

  register(email: string, password: string, fullName?: string): Observable<RegisterResponse> {
    return this.http
      .post<RegisterResponse>(`${API_BASE_URL}/auth/register`, {
        email,
        password,
        full_name: fullName || null,
      })
      .pipe(
        tap((res) => {
          this.persistTokens(res.tokens);
          this.userSignal.set(res.user);
          localStorage.setItem(USER_ID_KEY, res.user.id);
        }),
      );
  }

  refreshSession(): Observable<TokenResponse> {
    const refresh = localStorage.getItem(REFRESH_KEY);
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
        tap((user) => {
          this.userSignal.set(user);
          localStorage.setItem(USER_ID_KEY, user.id);
        }),
      );
  }

  logout(): void {
    const refresh = localStorage.getItem(REFRESH_KEY);
    const access = this.accessToken();
    const userId = this.getUserId();

    const clearLocal = () => {
      const wipe$ = userId
        ? from(clearLocalDraftsForUser(userId)).pipe(catchError(() => of(null)))
        : from(clearAllLocalDrafts()).pipe(catchError(() => of(null)));
      wipe$.subscribe({
        complete: () => {
          localStorage.removeItem(ACCESS_KEY);
          localStorage.removeItem(REFRESH_KEY);
          localStorage.removeItem(USER_ID_KEY);
          Object.keys(sessionStorage)
            .filter((k) => k.startsWith('eq.home.'))
            .forEach((k) => sessionStorage.removeItem(k));
          this.accessToken.set(null);
          this.userSignal.set(null);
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
        catchError(() => of(null)),
        finalize(() => clearLocal()),
      )
      .subscribe();
  }

  getAccessToken(): string | null {
    return this.accessToken();
  }

  getRefreshToken(): string | null {
    return localStorage.getItem(REFRESH_KEY);
  }

  getUserId(): string | null {
    return this.userSignal()?.id ?? localStorage.getItem(USER_ID_KEY);
  }

  private persistTokens(tokens: TokenResponse): void {
    localStorage.setItem(ACCESS_KEY, tokens.access_token);
    localStorage.setItem(REFRESH_KEY, tokens.refresh_token);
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
