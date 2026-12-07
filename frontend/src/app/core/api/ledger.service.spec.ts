import { TestBed } from '@angular/core/testing';
import { HttpClientTestingModule, HttpTestingController } from '@angular/common/http/testing';

import { AuthService } from '../auth/auth.service';
import { API_BASE_URL } from './api-config';
import { LedgerService } from './ledger.service';

describe('LedgerService', () => {
  let service: LedgerService;
  let http: HttpTestingController;

  beforeEach(() => {
    TestBed.configureTestingModule({
      imports: [HttpClientTestingModule],
      providers: [
        LedgerService,
        {
          provide: AuthService,
          useValue: { getAccessToken: () => 'test-token' },
        },
      ],
    });
    service = TestBed.inject(LedgerService);
    http = TestBed.inject(HttpTestingController);
  });

  afterEach(() => http.verify());

  it('loads home summary with bearer token', () => {
    service.getHomeSummary().subscribe((res) => {
      expect(res.currency_code).toBe('PKR');
      expect(res.accounts.length).toBe(1);
    });
    const req = http.expectOne(`${API_BASE_URL}/home/summary`);
    expect(req.request.headers.get('Authorization')).toBe('Bearer test-token');
    req.flush({
      spendable_today: '1000',
      currency_code: 'PKR',
      accounts: [
        {
          id: 'a1',
          name: 'Cash',
          account_type: 'cash',
          currency_code: 'PKR',
          balance: '1000',
          created_at: '2026-01-01T00:00:00Z',
        },
      ],
      recent_transactions: [],
    });
  });

  it('posts rich expense payload', () => {
    service
      .createRichExpense({
        account_id: 'a1',
        amount: 500,
        occurred_on: '2026-12-07',
        splits: [{ person_id: 'p1', amount: 250 }],
      })
      .subscribe((txn) => expect(txn.txn_type).toBe('expense'));
    const req = http.expectOne(`${API_BASE_URL}/transactions/expenses/rich`);
    expect(req.request.method).toBe('POST');
    expect(req.request.body.splits.length).toBe(1);
    req.flush({
      id: 't1',
      account_id: 'a1',
      category_id: null,
      txn_type: 'expense',
      amount: '500.00',
      currency_code: 'PKR',
      occurred_on: '2026-12-07',
      note: null,
      merchant: null,
      category_name: null,
      account_name: 'Cash',
      created_at: '2026-12-07T00:00:00Z',
    });
  });

  it('settles an IOU', () => {
    service.settleIou('iou-1', 100).subscribe((iou) => expect(iou.status).toBe('open'));
    const req = http.expectOne(`${API_BASE_URL}/ious/iou-1/settle`);
    expect(req.request.method).toBe('POST');
    expect(req.request.body.amount).toBe(100);
    req.flush({
      id: 'iou-1',
      person_id: 'p1',
      person_name: 'Sara',
      direction: 'they_owe',
      amount: '200.00',
      remaining_amount: '100.00',
      currency_code: 'PKR',
      note: null,
      status: 'open',
      created_at: '2026-12-07T00:00:00Z',
    });
  });
});
