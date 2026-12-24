import { HttpClient, provideHttpClient, withInterceptors } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { TestBed } from '@angular/core/testing';

import { API_BASE_URL } from '../api/api-config';
import { AuthService } from '../auth/auth.service';
import { offlineReadInterceptor } from './offline-read.interceptor';
import { clearSaved } from './saved-copy';

describe('offlineReadInterceptor', () => {
  let http: HttpClient;
  let ctrl: HttpTestingController;
  let user = 'u1';

  beforeEach(() => {
    clearSaved();
    user = 'u1';
    TestBed.configureTestingModule({
      providers: [
        provideHttpClient(withInterceptors([offlineReadInterceptor])),
        provideHttpClientTesting(),
        { provide: AuthService, useValue: { getUserId: () => user } },
      ],
    });
    http = TestBed.inject(HttpClient);
    ctrl = TestBed.inject(HttpTestingController);
  });

  afterEach(() => clearSaved());

  const url = `${API_BASE_URL}/accounts`;
  const load = () => {
    const out: { body?: unknown; status?: number } = {};
    http.get(url).subscribe({ next: (b) => (out.body = b), error: (e) => (out.status = e.status) });
    return out;
  };
  const drop = () => ctrl.expectOne(url).error(new ProgressEvent('error'));

  it('answers from the saved copy when the connection drops', () => {
    load();
    ctrl.expectOne(url).flush([{ id: 'a1' }]);
    const offline = load();
    drop();
    expect(offline.body).toEqual([{ id: 'a1' }]);
  });

  it('does not show one user the copy saved for another', () => {
    load();
    ctrl.expectOne(url).flush([{ id: 'a1' }]);
    user = 'u2';
    const other = load();
    drop();
    expect(other.body).toBeUndefined();
    expect(other.status).toBe(0);
  });

  it('passes on a refusal from the server instead of using the copy', () => {
    load();
    ctrl.expectOne(url).flush([]);
    const refused = load();
    ctrl.expectOne(url).flush(null, { status: 403, statusText: 'Forbidden' });
    expect(refused.status).toBe(403);
  });
});
