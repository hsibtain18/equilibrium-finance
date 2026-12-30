import { TestBed } from '@angular/core/testing';
import { provideRouter } from '@angular/router';
import { of } from 'rxjs';

import { LedgerService } from '../../core/api/ledger.service';
import { CurrencyService } from '../../core/currency/currency.service';
import { PlanService } from '../../core/plan/plan.service';
import { ReportsComponent } from './reports.component';

describe('ReportsComponent on the free plan', () => {
  let explain: jasmine.Spy;

  function setup(months: number | null): ReportsComponent {
    explain = jasmine.createSpy('explain').and.resolveTo();
    TestBed.configureTestingModule({
      providers: [
        provideRouter([]),
        {
          provide: LedgerService,
          useValue: { monthlyReport: () => of(null), rangeReport: () => of(null) },
        },
        { provide: CurrencyService, useValue: {} },
        { provide: PlanService, useValue: { limit: () => months, load: () => undefined, explain, status: () => null } },
      ],
    });
    return TestBed.runInInjectionContext(() => new ReportsComponent());
  }

  it('stops at three months and explains why', () => {
    const page = setup(3);
    page.shift(-1);
    page.shift(-1);
    expect(explain).not.toHaveBeenCalled();
    const oldest = page.month();
    page.shift(-1);
    expect(page.month()).toBe(oldest);
    expect(explain).toHaveBeenCalledTimes(1);

    page.pick('3');
    expect(page.span()).toBe('3');
    for (const span of ['6', '12', 'custom'] as const) page.pick(span);
    expect(page.span()).toBe('3');
    expect(explain).toHaveBeenCalledTimes(4);
  });

  it('shows everything when there is no limit', () => {
    const page = setup(null);
    for (let i = 0; i < 6; i++) page.shift(-1);
    page.pick('12');
    expect(page.span()).toBe('12');
    expect(explain).not.toHaveBeenCalled();
  });
});
