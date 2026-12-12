import { HttpClient, provideHttpClient, withInterceptors } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { TestBed, fakeAsync, tick } from '@angular/core/testing';

import { ApiStatusService, apiErrorMessage } from './api-status.service';
import { retryInterceptor } from './retry.interceptor';

describe('retryInterceptor', () => {
  let http: HttpClient;
  let ctrl: HttpTestingController;
  let status: ApiStatusService;

  beforeEach(() => {
    TestBed.configureTestingModule({
      providers: [provideHttpClient(withInterceptors([retryInterceptor])), provideHttpClientTesting()],
    });
    http = TestBed.inject(HttpClient);
    ctrl = TestBed.inject(HttpTestingController);
    status = TestBed.inject(ApiStatusService);
  });

  afterEach(() => ctrl.verify());

  it('retries a GET after a gateway error and succeeds', fakeAsync(() => {
    let body: unknown;
    http.get('/api/x').subscribe((b) => (body = b));
    ctrl.expectOne('/api/x').flush('down', { status: 503, statusText: 'Unavailable' });
    tick(350);
    ctrl.expectOne('/api/x').flush({ ok: true });
    expect(body).toEqual({ ok: true });
    expect(status.loadFailed()).toBeFalse();
  }));

  it('reports a failure once retries run out', fakeAsync(() => {
    let failed = false;
    http.get('/api/x').subscribe({ error: () => (failed = true) });
    ctrl.expectOne('/api/x').flush('down', { status: 502, statusText: 'Bad gateway' });
    tick(350);
    ctrl.expectOne('/api/x').flush('down', { status: 502, statusText: 'Bad gateway' });
    tick(1400);
    ctrl.expectOne('/api/x').flush('down', { status: 502, statusText: 'Bad gateway' });
    expect(failed).toBeTrue();
    expect(status.loadFailed()).toBeTrue();
  }));

  it('never retries writes or client errors', () => {
    http.post('/api/x', {}).subscribe({ error: () => undefined });
    ctrl.expectOne('/api/x').flush('down', { status: 503, statusText: 'Unavailable' });
    http.get('/api/y').subscribe({ error: () => undefined });
    ctrl.expectOne('/api/y').flush({ detail: 'nope' }, { status: 404, statusText: 'Not found' });
    expect(status.loadFailed()).toBeFalse();
  });
});

describe('apiErrorMessage', () => {
  it('reads string details, validation lists and network errors', () => {
    expect(apiErrorMessage({ error: { detail: 'Account not found' } }, 'x')).toBe('Account not found');
    expect(
      apiErrorMessage({ error: { detail: [{ loc: ['body', 'amount'], msg: 'must be > 0' }] } }, 'x'),
    ).toBe('amount: must be > 0');
    expect(apiErrorMessage({ status: 0 }, 'x')).toContain("Can't reach the server");
    expect(apiErrorMessage({ status: 500 }, 'x')).toContain('our side');
    expect(apiErrorMessage(null, 'fallback')).toBe('fallback');
  });
});
