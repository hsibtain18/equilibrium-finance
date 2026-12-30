import { TestBed } from '@angular/core/testing';
import { Router } from '@angular/router';
import { Subject, of } from 'rxjs';

import { ConfirmService } from '../../shared/confirm/confirm.service';
import { LedgerService } from '../api/ledger.service';
import { SampleLockService } from './sample-lock.service';

describe('SampleLockService', () => {
  let ledger: { clearSampleData: jasmine.Spy; changed: Subject<void> };
  let router: jasmine.SpyObj<Router>;
  let confirm: jasmine.SpyObj<ConfirmService>;

  function setup(answer: boolean): SampleLockService {
    ledger = { clearSampleData: jasmine.createSpy().and.returnValue(of({})), changed: new Subject<void>() };
    router = jasmine.createSpyObj<Router>('Router', ['navigateByUrl']);
    confirm = jasmine.createSpyObj<ConfirmService>('ConfirmService', ['ask']);
    confirm.ask.and.resolveTo(answer);
    TestBed.configureTestingModule({
      providers: [
        { provide: LedgerService, useValue: ledger },
        { provide: Router, useValue: router },
        { provide: ConfirmService, useValue: confirm },
      ],
    });
    return TestBed.inject(SampleLockService);
  }

  it('keeps the sample data when the popup is dismissed', async () => {
    expect(await setup(false).explain()).toBeFalse();
    expect(ledger.clearSampleData).not.toHaveBeenCalled();
  });

  it('clears it on request and returns home, asking only once for two taps', async () => {
    const lock = setup(true);
    const results = await Promise.all([lock.explain(), lock.explain()]);
    expect(results).toEqual([true, true]);
    expect(confirm.ask).toHaveBeenCalledTimes(1);
    expect(ledger.clearSampleData).toHaveBeenCalledTimes(1);
    expect(router.navigateByUrl).toHaveBeenCalledWith('/home');
  });
});
