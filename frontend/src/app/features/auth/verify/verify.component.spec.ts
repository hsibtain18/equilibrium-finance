import { provideHttpClient } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { TestBed } from '@angular/core/testing';
import { ActivatedRoute, Router, convertToParamMap, provideRouter } from '@angular/router';

import { VerifyComponent } from './verify.component';

describe('VerifyComponent', () => {
  let http: HttpTestingController;
  let page: VerifyComponent;
  let go: jasmine.Spy;

  beforeEach(() => {
    TestBed.configureTestingModule({
      imports: [VerifyComponent],
      providers: [
        provideHttpClient(),
        provideHttpClientTesting(),
        provideRouter([]),
        { provide: ActivatedRoute, useValue: { snapshot: { queryParamMap: convertToParamMap({ returnUrl: '/friends' }) } } },
      ],
    });
    http = TestBed.inject(HttpTestingController);
    go = spyOn(TestBed.inject(Router), 'navigateByUrl').and.resolveTo(true);
    page = TestBed.createComponent(VerifyComponent).componentInstance;
  });
  afterEach(() => localStorage.clear());

  it('confirms the code and carries on to where they were going', () => {
    page.form.setValue({ code: '123456' });
    page.confirm();
    const req = http.expectOne((r) => r.url.endsWith('/auth/email/verify'));
    expect(req.request.body).toEqual({ code: '123456' });
    req.flush({ id: 'u', email: 'a@b.c', currency_code: 'PKR', email_verified: true });
    expect(go).toHaveBeenCalledWith('/friends');
  });

  it('stays put and explains a wrong code', () => {
    page.form.setValue({ code: '000000' });
    page.confirm();
    http.expectOne((r) => r.url.endsWith('/auth/email/verify')).flush({ detail: 'Wrong code' }, { status: 400, statusText: 'Bad' });
    expect(page.error()).toBe('Wrong code');
    expect(go).not.toHaveBeenCalled();
  });
});
