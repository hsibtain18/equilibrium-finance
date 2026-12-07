import { TestBed } from '@angular/core/testing';
import { of, throwError } from 'rxjs';

import { LedgerService } from '../api/ledger.service';
import { AuthService } from '../auth/auth.service';
import { OfflineSyncService } from './offline-sync.service';

describe('OfflineSyncService', () => {
  let service: OfflineSyncService;
  let ledger: jasmine.SpyObj<LedgerService>;

  beforeEach(() => {
    ledger = jasmine.createSpyObj('LedgerService', ['pushOfflineDrafts']);
    TestBed.configureTestingModule({
      providers: [
        OfflineSyncService,
        { provide: LedgerService, useValue: ledger },
        { provide: AuthService, useValue: { getAccessToken: () => 'tok' } },
      ],
    });
    service = TestBed.inject(OfflineSyncService);
  });

  it('pushes drafts when online sync is requested', () => {
    ledger.pushOfflineDrafts.and.returnValue(of({ pushed: 2, total: 2 }));
    service.syncNow().subscribe((res) => {
      expect(res.pushed).toBe(2);
      expect(res.total).toBe(2);
    });
    expect(ledger.pushOfflineDrafts).toHaveBeenCalled();
  });

  it('returns zeros when push fails', () => {
    ledger.pushOfflineDrafts.and.returnValue(throwError(() => new Error('offline')));
    service.syncNow().subscribe((res) => {
      expect(res.pushed).toBe(0);
      expect(res.total).toBe(0);
    });
  });
});
