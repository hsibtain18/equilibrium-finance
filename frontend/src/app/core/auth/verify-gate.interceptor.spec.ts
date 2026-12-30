import { HttpClient, provideHttpClient, withInterceptors } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { TestBed } from '@angular/core/testing';
import { Router, provideRouter } from '@angular/router';

import { UNVERIFIED_MESSAGE, verifyGateInterceptor } from './verify-gate.interceptor';

describe('verifyGateInterceptor', () => {
  function call(detail: string): jasmine.Spy {
    TestBed.configureTestingModule({
      providers: [provideRouter([]), provideHttpClient(withInterceptors([verifyGateInterceptor])), provideHttpClientTesting()],
    });
    const navigate = spyOn(TestBed.inject(Router), 'navigate').and.resolveTo(true);
    TestBed.inject(HttpClient).get('/x').subscribe({ error: () => undefined });
    TestBed.inject(HttpTestingController).expectOne('/x').flush({ detail }, { status: 403, statusText: 'Forbidden' });
    return navigate;
  }

  it('sends an unconfirmed account to the code screen', () => {
    expect(call(UNVERIFIED_MESSAGE)).toHaveBeenCalledWith(['/auth/verify'], jasmine.anything());
  });

  it('leaves other refusals to the screen that asked', () => {
    expect(call('Admins only')).not.toHaveBeenCalled();
  });
});
