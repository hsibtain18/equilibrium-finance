import { TestBed } from '@angular/core/testing';
import { firstValueFrom, of, throwError } from 'rxjs';

import { LedgerService } from '../api/ledger.service';
import { AuthService } from '../auth/auth.service';
import { OfflineSyncService } from './offline-sync.service';

describe('OfflineSyncService', () => {
  let service: OfflineSyncService;
  let ledger: jasmine.SpyObj<LedgerService>;

  beforeEach(() => {
    ledger = jasmine.createSpyObj('LedgerService', ['pushOfflineDrafts', 'createExpense', 'createRichExpense']);
    TestBed.configureTestingModule({
      providers: [
        OfflineSyncService,
        { provide: LedgerService, useValue: ledger },
        {
          provide: AuthService,
          useValue: { getAccessToken: () => 'tok', getUserId: () => 'user-1' },
        },
      ],
    });
    service = TestBed.inject(OfflineSyncService);
  });

  it('pushes server drafts when online sync is requested', (done) => {
    ledger.pushOfflineDrafts.and.returnValue(of({ pushed: 2, total: 2 }));
    service.syncNow().subscribe((res) => {
      expect(res.pushed).toBe(2);
      expect(res.total).toBe(2);
      expect(res.local_pushed).toBe(0);
      expect(ledger.pushOfflineDrafts).toHaveBeenCalled();
      done();
    });
  });

  it('lists entries saved on this phone until they are removed', async () => {
    const entry = await firstValueFrom(service.enqueueExpenseDraft({ amount: 120, merchant: 'Bus', occurred_on: '2026-12-31' }));
    ledger.createExpense.and.returnValue(throwError(() => ({ status: 0 })));
    ledger.pushOfflineDrafts.and.returnValue(throwError(() => ({ status: 0 })));
    await firstValueFrom(service.listLocal());
    expect(service.waiting().map((w) => w.label)).toContain('Bus');

    await firstValueFrom(service.remove(entry.id));
    await firstValueFrom(service.listLocal());
    expect(service.waiting().map((w) => w.label)).not.toContain('Bus');
  });

  it('returns local zeros when push fails', (done) => {
    ledger.pushOfflineDrafts.and.returnValue(throwError(() => new Error('offline')));
    service.syncNow().subscribe((res) => {
      expect(res.pushed).toBe(0);
      expect(res.total).toBe(0);
      done();
    });
  });
});
