import { TestBed } from '@angular/core/testing';
import { of, throwError } from 'rxjs';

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

  it('returns local zeros when push fails', (done) => {
    ledger.pushOfflineDrafts.and.returnValue(throwError(() => new Error('offline')));
    service.syncNow().subscribe((res) => {
      expect(res.pushed).toBe(0);
      expect(res.total).toBe(0);
      done();
    });
  });
});
