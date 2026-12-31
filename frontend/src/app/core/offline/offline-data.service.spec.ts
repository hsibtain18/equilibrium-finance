import { TestBed } from '@angular/core/testing';
import { of } from 'rxjs';

import { localToday } from '../../shared/date/local-date';
import { LedgerService } from '../api/ledger.service';
import { AuthService } from '../auth/auth.service';
import { OfflineDataService, SAVED_DAYS } from './offline-data.service';
import { clearSaved, writeSaved } from './saved-copy';

describe('OfflineDataService', () => {
  let ledger: jasmine.SpyObj<LedgerService>;

  beforeEach(() => {
    ledger = jasmine.createSpyObj<LedgerService>('LedgerService', [
      'getOnboardingStatus',
      'getSettings',
      'listAccounts',
      'listCategories',
      'listPeople',
      'listGroups',
      'getQuickDefaults',
      'getHomeSummary',
      'listBudgets',
      'listSavings',
      'listRecurring',
      'monthlyReport',
      'listTransactions',
    ]);
    for (const spy of Object.values(ledger) as jasmine.Spy[]) spy.and.returnValue(of([]));
    TestBed.configureTestingModule({
      providers: [
        { provide: LedgerService, useValue: ledger },
        { provide: AuthService, useValue: { getAccessToken: () => 'tok', getUserId: () => 'u-saved', loadMe: () => of({}) } },
      ],
    });
  });

  afterEach(() => clearSaved());

  it('saves the last 31 days, this month included, and the screens that need a connection otherwise', () => {
    const service = TestBed.inject(OfflineDataService);
    service.refresh();

    const now = new Date();
    const from = localToday(new Date(now.getFullYear(), now.getMonth(), now.getDate() - (SAVED_DAYS - 1)));
    const to = localToday(new Date(now.getFullYear(), now.getMonth() + 1, 0));
    expect(ledger.listTransactions).toHaveBeenCalledWith(jasmine.objectContaining({ date_from: from, date_to: to }));
    expect(ledger.listRecurring).toHaveBeenCalled();
    expect(ledger.monthlyReport).toHaveBeenCalledWith(now.getFullYear(), now.getMonth() + 1);
  });

  it('still shows the saved copy after the month has changed', () => {
    writeSaved('u-saved', 'month-log', { savedAt: '2020-01-31T10:00:00Z', rows: [{ id: 't1' }] });
    expect(TestBed.inject(OfflineDataService).savedLog()?.rows.length).toBe(1);
  });
});
