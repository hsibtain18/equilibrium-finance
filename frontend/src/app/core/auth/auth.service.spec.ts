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

  it('clears session on logout', () => {
    localStorage.setItem('eq_access_token', 'access');
    localStorage.setItem('eq_refresh_token', 'refresh');
    service.logout();
    expect(service.getAccessToken()).toBeNull();
    expect(localStorage.getItem('eq_access_token')).toBeNull();
    expect(navigateByUrl).toHaveBeenCalledWith('/auth/login');
  });
});
