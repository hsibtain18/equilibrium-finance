import { HttpClient, provideHttpClient, withInterceptors } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { TestBed } from '@angular/core/testing';

import { AuthService } from '../auth/auth.service';
import { cacheInterceptor, clearApiCache } from './cache.interceptor';

describe('cacheInterceptor', () => {
  let http: HttpClient;
  let ctrl: HttpTestingController;
  let token = 'a';

  beforeEach(() => {
    clearApiCache();
    token = 'a';
    TestBed.configureTestingModule({
      providers: [
        provideHttpClient(withInterceptors([cacheInterceptor])),
        provideHttpClientTesting(),
        { provide: AuthService, useValue: { getAccessToken: () => token } },
      ],
    });
    http = TestBed.inject(HttpClient);
    ctrl = TestBed.inject(HttpTestingController);
  });

  afterEach(() => ctrl.verify());

  it('shares one request between concurrent callers and serves the next from cache', () => {
    const seen: unknown[] = [];
    http.get('/api/v1/people').subscribe((b) => seen.push(b));
    http.get('/api/v1/people').subscribe((b) => seen.push(b));
    ctrl.expectOne('/api/v1/people').flush([{ id: 1 }]);
    http.get('/api/v1/people').subscribe((b) => seen.push(b));
    ctrl.expectNone('/api/v1/people');
    expect(seen.length).toBe(3);
  });

  it('clears the cache after any write', () => {
    http.get('/api/v1/accounts').subscribe();
    ctrl.expectOne('/api/v1/accounts').flush([]);
    http.post('/api/v1/accounts', {}).subscribe();
    ctrl.expectOne({ method: 'POST', url: '/api/v1/accounts' }).flush({});
    http.get('/api/v1/accounts').subscribe();
    ctrl.expectOne('/api/v1/accounts').flush([]);
  });

  it('has already cleared the cache when the caller hears the write finished', () => {
    http.get('/api/v1/budgets').subscribe();
    ctrl.expectOne('/api/v1/budgets').flush([{ id: 'old' }]);
    const seen: unknown[] = [];
    // Screens reload from inside this callback, so it must not be served what was there before.
    http.post('/api/v1/onboarding/sample-data/clear', {}).subscribe(() => {
      http.get('/api/v1/budgets').subscribe((b) => seen.push(b));
    });
    ctrl.expectOne({ method: 'POST', url: '/api/v1/onboarding/sample-data/clear' }).flush({});
    ctrl.expectOne('/api/v1/budgets').flush([]);
    expect(seen).toEqual([[]]);
  });

  it('keeps users apart and skips uncached paths', () => {
    http.get('/api/v1/groups').subscribe();
    ctrl.expectOne('/api/v1/groups').flush([]);
    token = 'b';
    http.get('/api/v1/groups').subscribe();
    ctrl.expectOne('/api/v1/groups').flush([]);
    http.get('/api/v1/transactions').subscribe();
    http.get('/api/v1/transactions').subscribe();
    expect(ctrl.match('/api/v1/transactions').length).toBe(2);
  });

  it('also caches onboarding status and the country list until a write', () => {
    http.get('/api/v1/onboarding/status').subscribe();
    ctrl.expectOne('/api/v1/onboarding/status').flush({});
    http.get('/api/v1/onboarding/status').subscribe();
    ctrl.expectNone('/api/v1/onboarding/status');
    http.get('/api/v1/auth/countries').subscribe();
    ctrl.expectOne('/api/v1/auth/countries').flush([]);
    http.get('/api/v1/auth/countries').subscribe();
    ctrl.expectNone('/api/v1/auth/countries');
    http.post('/api/v1/transactions', {}).subscribe();
    ctrl.expectOne({ method: 'POST', url: '/api/v1/transactions' }).flush({});
    http.get('/api/v1/onboarding/status').subscribe();
    ctrl.expectOne('/api/v1/onboarding/status').flush({});
  });

  it('does not cache failures', () => {
    http.get('/api/v1/categories').subscribe({ error: () => undefined });
    ctrl.expectOne('/api/v1/categories').flush('x', { status: 500, statusText: 'Err' });
    http.get('/api/v1/categories').subscribe();
    ctrl.expectOne('/api/v1/categories').flush([]);
  });
});
