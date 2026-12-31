import { HttpClient, provideHttpClient, withInterceptors } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { TestBed } from '@angular/core/testing';

import { quietSampleLock } from './sample-lock.context';
import { sampleLockInterceptor } from './sample-lock.interceptor';
import { SampleLockService } from './sample-lock.service';

describe('sampleLockInterceptor', () => {
  let explain: jasmine.Spy;
  let http: HttpClient;
  let server: HttpTestingController;
  const refusal = { detail: 'Clear sample data first, then you can add or edit. Sample data is for exploring only.' };

  beforeEach(() => {
    explain = jasmine.createSpy('explain').and.resolveTo(false);
    TestBed.configureTestingModule({
      providers: [
        provideHttpClient(withInterceptors([sampleLockInterceptor])),
        provideHttpClientTesting(),
        { provide: SampleLockService, useValue: { explain } },
      ],
    });
    http = TestBed.inject(HttpClient);
    server = TestBed.inject(HttpTestingController);
  });

  it('explains when something the user did is refused', () => {
    http.post('/expenses', {}).subscribe({ error: () => undefined });
    server.expectOne('/expenses').flush(refusal, { status: 409, statusText: 'Conflict' });

    expect(explain).toHaveBeenCalled();
  });

  it('stays silent for a request the app sent by itself', () => {
    http.post('/offline-drafts/push', {}, { context: quietSampleLock() }).subscribe({ error: () => undefined });
    server.expectOne('/offline-drafts/push').flush(refusal, { status: 409, statusText: 'Conflict' });

    expect(explain).not.toHaveBeenCalled();
  });
});
