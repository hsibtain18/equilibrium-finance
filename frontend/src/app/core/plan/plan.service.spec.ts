import { HttpClient, provideHttpClient, withInterceptors } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { TestBed } from '@angular/core/testing';
import { Router } from '@angular/router';
import { of, throwError } from 'rxjs';

import { ConfirmService } from '../../shared/confirm/confirm.service';
import { PlanCounts, PlanStatus } from '../api/ledger.models';
import { LedgerService } from '../api/ledger.service';
import { planLimitInterceptor } from './plan-limit.interceptor';
import { PlanService } from './plan.service';

const FREE: PlanCounts = { trips: 2, recurring: 3, budgets: 3, goals: 2, reminders: 5, report_months: 3 };
const NONE: PlanCounts = { trips: null, recurring: null, budgets: null, goals: null, reminders: null, report_months: null };

function status(trips: number, plan: 'free' | 'plus' = 'free'): PlanStatus {
  return {
    enabled: true,
    plan,
    limits: plan === 'free' ? FREE : NONE,
    free: FREE,
    used: { trips, recurring: 0, budgets: 0, goals: 0, reminders: 0 },
    ai_free: 3,
    ai_plus: 50,
  };
}

describe('PlanService', () => {
  let ledger: { getPlan: jasmine.Spy };
  let router: jasmine.SpyObj<Router>;
  let confirm: jasmine.SpyObj<ConfirmService>;

  function setup(answer = false): PlanService {
    ledger = { getPlan: jasmine.createSpy() };
    router = jasmine.createSpyObj<Router>('Router', ['navigateByUrl']);
    confirm = jasmine.createSpyObj<ConfirmService>('ConfirmService', ['ask']);
    confirm.ask.and.resolveTo(answer);
    TestBed.configureTestingModule({
      providers: [
        provideHttpClient(withInterceptors([planLimitInterceptor])),
        provideHttpClientTesting(),
        { provide: LedgerService, useValue: ledger },
        { provide: Router, useValue: router },
        { provide: ConfirmService, useValue: confirm },
      ],
    });
    return TestBed.inject(PlanService);
  }

  it('limits nothing when the server has no plan to give', async () => {
    const plan = setup();
    ledger.getPlan.and.returnValue(throwError(() => ({ status: 404 })));
    await plan.refresh();
    expect(plan.full('trips', 99)).toBeFalse();
    expect(await plan.allows('trips', 99)).toBeTrue();
    expect(confirm.ask).not.toHaveBeenCalled();
  });

  it('explains a full plan once and opens the plans on request', async () => {
    const plan = setup(true);
    ledger.getPlan.and.returnValue(of(status(2)));
    await plan.refresh();
    expect(await plan.allows('trips')).toBeFalse();
    await plan.explain('again');
    expect(confirm.ask).toHaveBeenCalledTimes(1);
    expect(confirm.ask.calls.mostRecent().args[0].message).toContain('2 active trips');
    expect(router.navigateByUrl).toHaveBeenCalledWith('/plan');
  });

  it('asks the server again before refusing, in case a place was freed elsewhere', async () => {
    const plan = setup();
    ledger.getPlan.and.returnValue(of(status(2)));
    await plan.refresh();
    ledger.getPlan.and.returnValue(of(status(1)));
    expect(await plan.allows('trips')).toBeTrue();
    expect(confirm.ask).not.toHaveBeenCalled();
  });

  it('does not mention Plus while the limits are switched off', async () => {
    const plan = setup(true);
    ledger.getPlan.and.returnValue(of({ ...status(0), enabled: false, limits: NONE }));
    await plan.refresh();
    await plan.explain('All 3 AI queries used.');
    expect(confirm.ask.calls.mostRecent().args[0].message).toBe('All 3 AI queries used.');
    expect(router.navigateByUrl).not.toHaveBeenCalled();
  });

  it('does not limit a Plus account', async () => {
    const plan = setup();
    ledger.getPlan.and.returnValue(of(status(40, 'plus')));
    await plan.refresh();
    expect(await plan.allows('trips')).toBeTrue();
  });

  it('opens the popup when the server refuses with 402, and not for other errors', () => {
    setup();
    const http = TestBed.inject(HttpClient);
    const mock = TestBed.inject(HttpTestingController);
    const send = (code: number) => {
      http.post('/x', {}).subscribe({ error: () => undefined });
      mock.expectOne('/x').flush({ detail: 'The free plan has 2 savings goals. Delete one to add another.' }, { status: code, statusText: 'no' });
    };
    send(400);
    expect(confirm.ask).not.toHaveBeenCalled();
    send(402);
    expect(confirm.ask.calls.mostRecent().args[0].message).toContain('2 savings goals');
  });
});
