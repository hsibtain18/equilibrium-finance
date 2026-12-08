import { HttpClient } from '@angular/common/http';
import { Injectable, computed, inject, signal } from '@angular/core';
import { Router } from '@angular/router';
import { Observable, tap } from 'rxjs';

import { API_BASE_URL } from '../api/api-config';
import { RegisterResponse, SocialProviderPublic, TokenResponse, UserPublic } from './auth.models';

const ACCESS_KEY = 'eq_access_token';
const REFRESH_KEY = 'eq_refresh_token';

@Injectable({ providedIn: 'root' })
export class AuthService {
  private readonly http = inject(HttpClient);
  private readonly router = inject(Router);

  private readonly accessToken = signal<string | null>(localStorage.getItem(ACCESS_KEY));
  private readonly userSignal = signal<UserPublic | null>(null);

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
        }),
      );
  }

  loadMe(): Observable<UserPublic> {
    return this.http
      .get<UserPublic>(`${API_BASE_URL}/auth/me`, {
        headers: { Authorization: `Bearer ${this.accessToken()}` },
      })
      .pipe(tap((user) => this.userSignal.set(user)));
  }

  logout(): void {
    localStorage.removeItem(ACCESS_KEY);
    localStorage.removeItem(REFRESH_KEY);
    this.accessToken.set(null);
    this.userSignal.set(null);
    void this.router.navigateByUrl('/auth/login');
  }

  getAccessToken(): string | null {
    return this.accessToken();
  }

  private persistTokens(tokens: TokenResponse): void {
    localStorage.setItem(ACCESS_KEY, tokens.access_token);
    localStorage.setItem(REFRESH_KEY, tokens.refresh_token);
    this.accessToken.set(tokens.access_token);
  }
}
