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

  it('posts AI parse text and returns drafts', () => {
    service.parseExpenseText('Nayatel 3500 yesterday').subscribe((res) => {
      expect(res.source).toBe('heuristic');
      expect(res.drafts[0].amount).toBe('3500.00');
    });
    const req = http.expectOne(`${API_BASE_URL}/ai/parse`);
    expect(req.request.method).toBe('POST');
    expect(req.request.body).toEqual({ text: 'Nayatel 3500 yesterday' });
    expect(req.request.headers.get('Authorization')).toBe('Bearer test-token');
    req.flush({
      source: 'heuristic',
      raw_text: 'Nayatel 3500 yesterday',
      model: null,
      drafts: [{ kind: 'expense', amount: '3500.00', occurred_on: '2026-03-07', split_with: [], warnings: [] }],
    });
  });

  it('calls AI learn, memory, ask and nudges endpoints', () => {
    service.learnMerchant({ merchant: 'Imtiaz', category_id: 'c1' }).subscribe();
    const learn = http.expectOne(`${API_BASE_URL}/ai/learn`);
    expect(learn.request.method).toBe('POST');
    expect(learn.request.body).toEqual({ merchant: 'Imtiaz', category_id: 'c1' });
    learn.flush({});

    service.listMerchantMemory().subscribe();
    http.expectOne(`${API_BASE_URL}/ai/memory`).flush([]);

    service.deleteMerchantMemory('m1').subscribe();
    const del = http.expectOne(`${API_BASE_URL}/ai/memory/m1`);
    expect(del.request.method).toBe('DELETE');
    del.flush(null);

    service.askLedger('Who owes me?').subscribe((res) => expect(res.intent).toBe('owed_to_me'));
    const ask = http.expectOne(`${API_BASE_URL}/ai/ask`);
    expect(ask.request.body).toEqual({ question: 'Who owes me?' });
    ask.flush({ intent: 'owed_to_me', answer: 'x', rows: [], source: 'rules' });

    service.getAiNudges().subscribe((n) => expect(n.length).toBe(1));
    const nudges = http.expectOne(`${API_BASE_URL}/ai/nudges`);
    expect(nudges.request.method).toBe('GET');
    nudges.flush([{ id: 'quiet', kind: 'quiet', severity: 'info', title: 't', body: 'b', action_url: null }]);
  });

  it('loads AI status', () => {
    service.getAiStatus().subscribe((status) => {
      expect(status.model).toBe('qwen2.5:1.5b');
      expect(status.fallback_heuristic).toBeTrue();
    });
    const req = http.expectOne(`${API_BASE_URL}/ai/status`);
    expect(req.request.method).toBe('GET');
    req.flush({
      enabled: true,
      llm_reachable: false,
      model: 'qwen2.5:1.5b',
      base_url: 'http://127.0.0.1:11434',
      fallback_heuristic: true,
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

  it('gets a transaction by id', () => {
    service.getTransaction('t1').subscribe((txn) => expect(txn.id).toBe('t1'));
    const req = http.expectOne(`${API_BASE_URL}/transactions/t1`);
    expect(req.request.method).toBe('GET');
    req.flush({
      id: 't1',
      account_id: 'a1',
      category_id: null,
      txn_type: 'expense',
      amount: '150.00',
      currency_code: 'PKR',
      occurred_on: '2026-12-07',
      note: null,
      merchant: 'Cafe',
      category_name: null,
      account_name: 'Cash',
      created_at: '2026-12-07T00:00:00Z',
    });
  });

  it('uploads a receipt as multipart', () => {
    const file = new File([new Uint8Array([1, 2, 3])], 'bill.jpg', { type: 'image/jpeg' });
    service.uploadReceipt('t1', file).subscribe((txn) => {
      expect(txn.receipt_url).toContain('/api/v1/receipts/');
    });
    const req = http.expectOne(`${API_BASE_URL}/transactions/t1/receipt`);
    expect(req.request.method).toBe('POST');
    expect(req.request.body instanceof FormData).toBeTrue();
    req.flush({
      id: 't1',
      account_id: 'a1',
      category_id: null,
      txn_type: 'expense',
      amount: '150.00',
      currency_code: 'PKR',
      occurred_on: '2026-12-07',
      note: null,
      merchant: null,
      receipt_url: '/api/v1/receipts/t1_abc.jpg',
      category_name: null,
      account_name: 'Cash',
      created_at: '2026-12-07T00:00:00Z',
    });
  });

  it('loads and patches settings', () => {
    service.getSettings().subscribe((s) => expect(s.hide_balances).toBeFalse());
    http.expectOne(`${API_BASE_URL}/settings`).flush({
      hide_balances: false,
      display_name: 'Hassan',
      phone: null,
      city: null,
      email: 'h@example.com',
    });

    service.updateSettings({ hide_balances: true }).subscribe((s) => {
      expect(s.hide_balances).toBeTrue();
    });
    const patch = http.expectOne(`${API_BASE_URL}/settings`);
    expect(patch.request.method).toBe('PATCH');
    patch.flush({
      hide_balances: true,
      display_name: 'Hassan',
      phone: null,
      city: null,
      email: 'h@example.com',
    });
  });

  it('loads group detail and settles', () => {
    service.getGroupDetail('g1').subscribe((g) => expect(g.name).toBe('Trip'));
    http.expectOne(`${API_BASE_URL}/groups/g1`).flush({
      id: 'g1',
      name: 'Trip',
      group_type: 'trip',
      status: 'open',
      members: [],
      expenses: [],
      balances: [],
      created_at: '2026-12-07T00:00:00Z',
    });

    service.settleGroup('g1', 'done').subscribe((g) => expect(g.status).toBe('settled'));
    const settle = http.expectOne(`${API_BASE_URL}/groups/g1/settle`);
    expect(settle.request.body.note).toBe('done');
    settle.flush({
      id: 'g1',
      name: 'Trip',
      group_type: 'trip',
      status: 'settled',
      members: [],
      expenses: [],
      balances: [],
      created_at: '2026-12-07T00:00:00Z',
    });
  });
});
