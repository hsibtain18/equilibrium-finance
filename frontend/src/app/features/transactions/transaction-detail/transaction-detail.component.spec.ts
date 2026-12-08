import { ComponentFixture, TestBed } from '@angular/core/testing';
import { ActivatedRoute } from '@angular/router';
import { of } from 'rxjs';

import { LedgerService } from '../../../core/api/ledger.service';
import { TransactionDetailComponent } from './transaction-detail.component';

describe('TransactionDetailComponent', () => {
  let fixture: ComponentFixture<TransactionDetailComponent>;
  let ledger: jasmine.SpyObj<LedgerService>;

  beforeEach(async () => {
    ledger = jasmine.createSpyObj('LedgerService', [
      'getTransaction',
      'listEdits',
      'updateTransaction',
      'uploadReceipt',
      'receiptAbsoluteUrl',
      'getOnboardingStatus',
    ]);
    ledger.getOnboardingStatus.and.returnValue(
      of({
        tutorial_completed: true,
        sample_data_active: false,
        sample_country_code: null,
        has_accounts: true,
        has_transactions: true,
        is_empty: false,
        show_sample_clear_prompt: false,
      }),
    );
    ledger.getTransaction.and.returnValue(
      of({
        id: 't1',
        account_id: 'a1',
        category_id: null,
        txn_type: 'expense',
        amount: '150.00',
        currency_code: 'PKR',
        occurred_on: '2026-12-07',
        note: 'Tea',
        merchant: 'Cafe',
        tags: 'food',
        receipt_url: null,
        category_name: null,
        account_name: 'Cash',
        created_at: '2026-12-07T00:00:00Z',
      }),
    );
    ledger.listEdits.and.returnValue(of([]));
    ledger.receiptAbsoluteUrl.and.returnValue(null);

    await TestBed.configureTestingModule({
      imports: [TransactionDetailComponent],
      providers: [
        { provide: LedgerService, useValue: ledger },
        { provide: ActivatedRoute, useValue: { snapshot: { paramMap: { get: () => 't1' } } } },
      ],
    }).compileComponents();

    fixture = TestBed.createComponent(TransactionDetailComponent);
    fixture.detectChanges();
  });

  it('loads transaction into the edit form', () => {
    expect(ledger.getTransaction).toHaveBeenCalledWith('t1');
    const el: HTMLElement = fixture.nativeElement;
    expect(el.textContent).toContain('Edit transaction');
    expect(el.textContent).toContain('No receipt yet');
  });
});
