import { HttpClient, provideHttpClient, withInterceptors } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { TestBed } from '@angular/core/testing';
import { of, throwError } from 'rxjs';
import { HttpErrorResponse } from '@angular/common/http';

import { authInterceptor } from './auth.interceptor';
import { TokenResponse } from './auth.models';
import { AuthService } from './auth.service';

describe('authInterceptor', () => {
  let http: HttpClient;
  let ctrl: HttpTestingController;
  let auth: jasmine.SpyObj<AuthService>;

  beforeEach(() => {
    auth = jasmine.createSpyObj<AuthService>('AuthService', ['getAccessToken', 'refreshSession', 'logout']);
    auth.getAccessToken.and.returnValue('t');
    auth.refreshSession.and.returnValue(of({} as TokenResponse));
    TestBed.configureTestingModule({
      providers: [
        provideHttpClient(withInterceptors([authInterceptor])),
        provideHttpClientTesting(),
        { provide: AuthService, useValue: auth },
      ],
    });
    http = TestBed.inject(HttpClient);
    ctrl = TestBed.inject(HttpTestingController);
  });

  const expire = () => ctrl.expectOne('/x').flush(null, { status: 401, statusText: 'Unauthorized' });
  const failWith = (status: number) => throwError(() => new HttpErrorResponse({ status }));

  it('stays signed in when the network drops', () => {
    http.get('/x').subscribe({ error: () => undefined });
    ctrl.expectOne('/x').error(new ProgressEvent('error'));
    expect(auth.logout).not.toHaveBeenCalled();
  });

  it('stays signed in when the refresh cannot reach the server', () => {
    for (const status of [0, 503]) {
      auth.refreshSession.and.returnValue(failWith(status));
      http.get('/x').subscribe({ error: () => undefined });
      expire();
    }
    expect(auth.logout).not.toHaveBeenCalled();
  });

  it('stays signed in when the repeated request fails for an ordinary reason', () => {
    let seen = 0;
    http.post('/x', {}).subscribe({ error: (e) => (seen = e.status) });
    expire();
    ctrl.expectOne('/x').flush(null, { status: 422, statusText: 'Invalid' });
    expect(seen).toBe(422);
    expect(auth.logout).not.toHaveBeenCalled();
  });

  it('signs out when the refresh token is rejected', () => {
    auth.refreshSession.and.returnValue(failWith(401));
    http.get('/x').subscribe({ error: () => undefined });
    expire();
    expect(auth.logout).toHaveBeenCalledTimes(1);
  });

  it('signs out once when the new token is rejected too', () => {
    http.get('/x').subscribe({ error: () => undefined });
    expire();
    ctrl.expectOne('/x').flush(null, { status: 401, statusText: 'Unauthorized' });
    expect(auth.logout).toHaveBeenCalledTimes(1);
  });
});
