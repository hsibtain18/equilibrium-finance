import { TestBed } from '@angular/core/testing';
import { Subject, firstValueFrom, of, throwError } from 'rxjs';

import { LedgerService } from '../api/ledger.service';
import { AuthService } from '../auth/auth.service';
import { clearAllLocalDrafts, listLocalDrafts } from './offline-db';
import { OfflineSyncService } from './offline-sync.service';

describe('OfflineSyncService queue', () => {
  let service: OfflineSyncService;
  let ledger: jasmine.SpyObj<LedgerService>;

  beforeEach(async () => {
    await clearAllLocalDrafts();
    ledger = jasmine.createSpyObj<LedgerService>('LedgerService', [
      'pushOfflineDrafts',
      'createTransaction',
      'createTransfer',
    ]);
    ledger.pushOfflineDrafts.and.returnValue(of({ pushed: 0, total: 0 }));
    TestBed.configureTestingModule({
      providers: [
        { provide: LedgerService, useValue: ledger },
        { provide: AuthService, useValue: { getAccessToken: () => 'tok', getUserId: () => 'user-1' } },
      ],
    });
    service = TestBed.inject(OfflineSyncService);
    // Saving must not send straight away, so the tests decide when the sync happens.
    spyOnProperty(navigator, 'onLine').and.returnValue(false);
  });

  afterEach(() => clearAllLocalDrafts());

  it('sends each saved entry once when "back online" fires twice together', async () => {
    const sent = new Subject<never>();
    ledger.createTransaction.and.returnValue(sent);
    await firstValueFrom(
      service.enqueueTransaction({ txn_type: 'income', account_id: 'a', amount: 5, occurred_on: '2026-01-01' }),
    );

    const both = Promise.all([firstValueFrom(service.syncNow()), firstValueFrom(service.syncNow())]);
    setTimeout(() => {
      sent.next(undefined as never);
      sent.complete();
    }, 100);
    const results = await both;

    expect(ledger.createTransaction).toHaveBeenCalledTimes(1);
    expect(results.map((r) => r.local_pushed)).toEqual([1, 1]);
    expect(await listLocalDrafts('user-1')).toEqual([]);
  });

  it('keeps an entry queued while the server is unreachable', async () => {
    ledger.createTransfer.and.returnValue(throwError(() => ({ status: 0 })));
    await firstValueFrom(
      service.enqueueTransfer({ from_account_id: 'a', to_account_id: 'b', amount: 5, occurred_on: '2026-01-01' }),
    );
    await firstValueFrom(service.syncNow());

    expect((await listLocalDrafts('user-1')).map((r) => r.status)).toEqual(['queued']);
  });

  it('marks an entry the server refuses, with the reason', async () => {
    ledger.createTransfer.and.returnValue(throwError(() => ({ status: 422, error: { detail: 'Same account' } })));
    await firstValueFrom(
      service.enqueueTransfer({ from_account_id: 'a', to_account_id: 'a', amount: 5, occurred_on: '2026-01-01' }),
    );
    await firstValueFrom(service.syncNow());

    const rows = await listLocalDrafts('user-1');
    expect(rows.map((r) => [r.status, r.last_error])).toEqual([['failed', 'Same account']]);
  });
});
