import { TestBed } from '@angular/core/testing';
import { HttpClientTestingModule, HttpTestingController } from '@angular/common/http/testing';
import { Router } from '@angular/router';

import { API_BASE_URL } from '../api/api-config';
import { AuthService } from './auth.service';

describe('AuthService', () => {
  let service: AuthService;
  let http: HttpTestingController;
  let navigateByUrl: jasmine.Spy;

  beforeEach(() => {
    localStorage.clear();
    navigateByUrl = jasmine.createSpy('navigateByUrl');
    TestBed.configureTestingModule({
      imports: [HttpClientTestingModule],
      providers: [
        AuthService,
        { provide: Router, useValue: { navigateByUrl } },
      ],
    });
    service = TestBed.inject(AuthService);
    http = TestBed.inject(HttpTestingController);
  });

  afterEach(() => {
    http.verify();
    localStorage.clear();
  });

  it('persists tokens on login', () => {
    service.login('demo@example.com', 'secret').subscribe((tokens) => {
      expect(tokens.access_token).toBe('access');
      expect(service.getAccessToken()).toBe('access');
      expect(localStorage.getItem('eq_access_token')).toBe('access');
    });
    const req = http.expectOne(`${API_BASE_URL}/auth/login`);
    expect(req.request.method).toBe('POST');
    req.flush({
      access_token: 'access',
      refresh_token: 'refresh',
      token_type: 'bearer',
    });
  });

  it('clears session on logout after revoking refresh', (done) => {
    // Valid JWT shape so persistTokens can store eq_user_id from sub.
    const access =
      'eyJhbGciOiJIUzI1NiJ9.' +
      btoa(JSON.stringify({ sub: 'user-1', type: 'access' })) +
      '.sig';
    service.login('demo@example.com', 'secret').subscribe();
    http.expectOne(`${API_BASE_URL}/auth/login`).flush({
      access_token: access,
      refresh_token: 'refresh',
      token_type: 'bearer',
    });

    // Local draft wipe runs on IndexedDB, so wait for the redirect rather than a fixed delay.
    navigateByUrl.and.callFake((url: string) => {
      expect(url).toBe('/auth/login');
      expect(service.getAccessToken()).toBeNull();
      expect(localStorage.getItem('eq_access_token')).toBeNull();
      done();
      return Promise.resolve(true);
    });

    service.logout();
    const req = http.expectOne(`${API_BASE_URL}/auth/logout`);
    expect(req.request.method).toBe('POST');
    expect(req.request.body).toEqual({ refresh_token: 'refresh' });
    req.flush(null, { status: 204, statusText: 'No Content' });
  });

  it('refreshes session tokens', () => {
    localStorage.setItem('eq_refresh_token', 'old-refresh');
    service.refreshSession().subscribe((tokens) => {
      expect(tokens.access_token).toBe('new-access');
      expect(service.getAccessToken()).toBe('new-access');
      expect(localStorage.getItem('eq_refresh_token')).toBe('new-refresh');
    });
    const req = http.expectOne(`${API_BASE_URL}/auth/refresh`);
    expect(req.request.method).toBe('POST');
    expect(req.request.body).toEqual({ refresh_token: 'old-refresh' });
    req.flush({
      access_token: 'new-access',
      refresh_token: 'new-refresh',
      token_type: 'bearer',
    });
  });

  it('loads social providers and posts social login', () => {
    service.listSocialProviders().subscribe((rows) => {
      expect(rows.length).toBe(1);
      expect(rows[0].provider_key).toBe('google');
    });
    const list = http.expectOne(`${API_BASE_URL}/auth/social-providers`);
    expect(list.request.method).toBe('GET');
    list.flush([
      {
        provider_key: 'google',
        display_name: 'Google',
        client_id: 'abc',
        icon: 'google',
        sort_order: 1,
      },
    ]);

    service.socialLogin('google', 'id.token.value').subscribe((tokens) => {
      expect(tokens.access_token).toBe('social-access');
      expect(service.getAccessToken()).toBe('social-access');
    });
    const login = http.expectOne(`${API_BASE_URL}/auth/social/login`);
    expect(login.request.method).toBe('POST');
    expect(login.request.body).toEqual({ provider: 'google', id_token: 'id.token.value' });
    login.flush({
      access_token: 'social-access',
      refresh_token: 'social-refresh',
      token_type: 'bearer',
    });
  });
});
