import { provideHttpClient } from '@angular/common/http';
import { provideHttpClientTesting } from '@angular/common/http/testing';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { ActivatedRoute, Router, convertToParamMap } from '@angular/router';
import { of } from 'rxjs';

import { SplitLine, TransactionPublic } from '../../../core/api/ledger.models';
import { LedgerService } from '../../../core/api/ledger.service';
import { TransactionDetailComponent } from './transaction-detail.component';

describe('TransactionDetailComponent', () => {
  let fixture: ComponentFixture<TransactionDetailComponent>;
  let ledger: jasmine.SpyObj<LedgerService>;

  beforeEach(async () => {
    ledger = jasmine.createSpyObj('LedgerService', [
      'getTransaction',
      'listEdits',
      'listSplits',
      'listAccounts',
      'listCategories',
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
    ledger.listSplits.and.returnValue(
      of([
        { person_id: null, name: 'You', is_you: true, amount: '500', paid: '0', owes: '500', iou_status: 'none', iou_remaining: '0', iou_direction: null },
        { person_id: 'p1', name: 'Sara', is_you: false, amount: '500', paid: '0', owes: '500', iou_status: 'open', iou_remaining: '300', iou_direction: 'they_owe' },
        { person_id: 'p2', name: 'Ali', is_you: false, amount: '500', paid: '0', owes: '500', iou_status: 'settled', iou_remaining: '0', iou_direction: 'they_owe' },
      ]),
    );
    ledger.receiptAbsoluteUrl.and.returnValue(null);

    await TestBed.configureTestingModule({
      imports: [TransactionDetailComponent],
      providers: [
        provideHttpClient(),
        provideHttpClientTesting(),
        { provide: LedgerService, useValue: ledger },
        { provide: ActivatedRoute, useValue: { paramMap: of(convertToParamMap({ id: 't1' })) } },
      ],
    }).compileComponents();

    fixture = TestBed.createComponent(TransactionDetailComponent);
    fixture.detectChanges();
  });

  function text(): string {
    fixture.detectChanges();
    return ((fixture.nativeElement as HTMLElement).textContent ?? '').replace(/\s+/g, ' ');
  }

  function open(txn: Partial<TransactionPublic>, lines: SplitLine[] = []): void {
    ledger.getTransaction.and.returnValue(of({ ...fixture.componentInstance.txn()!, ...txn }));
    ledger.listSplits.and.returnValue(of(lines));
    fixture.componentInstance.load('t1');
  }

  it('opens as details, not as a form', () => {
    expect(ledger.getTransaction).toHaveBeenCalledWith('t1');
    expect(text()).toContain('Transaction details');
    expect(text()).toContain('Cafe');
    expect(text()).toContain('Cash');
    expect(text()).toContain('No receipt yet');
    expect((fixture.nativeElement as HTMLElement).querySelector('form')).toBeNull();
  });

  it('shows who the bill was split with and what is still owed', () => {
    expect(text()).toContain('Split with');
    expect(text()).toContain('Sara');
    expect(text()).toMatch(/Owes you\s*Rs\s*300/);
    expect(text()).toContain('Settled');
    expect(text()).toContain('Your share');
  });

  it('shows what each person paid when a friend covered part of the bill', () => {
    const line = { owes: '20', iou_direction: 'they_owe' };
    open({ amount: '80' }, [
      { ...line, person_id: null, name: 'You', is_you: true, is_owner: true, amount: '40', paid: '0', iou_status: 'none', iou_remaining: '0' },
      { ...line, person_id: 'p1', name: 'Sara', is_you: false, amount: '40', paid: '20', iou_status: 'open', iou_remaining: '20' },
    ]);
    expect(text()).toMatch(/You Share Rs\s*40 · paid Rs\s*60/);
    expect(text()).toMatch(/Sara Share Rs\s*40 · paid Rs\s*20 Owes you Rs\s*20/);
  });

  it("is read-only for a friend's expense and says what you owe", () => {
    const line = { owes: '40', iou_direction: 'they_owe', amount: '40', paid: '0' };
    open({ can_edit: false, added_by: 'Sara', account_name: null }, [
      { ...line, person_id: null, name: 'You', is_you: true, iou_status: 'open', iou_remaining: '40' },
      { ...line, person_id: 'p1', name: 'Sara', is_you: false, is_owner: true, iou_status: 'none', iou_remaining: '0' },
    ]);
    expect(text()).toContain('Added by Sara');
    expect(text()).toMatch(/You owe Rs\s*40/);
    expect(text()).toContain('Paid the bill');
    expect(text()).not.toContain('Delete transaction');
    expect(text()).not.toContain('Upload receipt');
    expect((fixture.nativeElement as HTMLElement).querySelector('.edit')).toBeNull();
  });

  it('opens the expense form to edit an expense', () => {
    const go = spyOn(TestBed.inject(Router), 'navigate').and.resolveTo(true);
    fixture.componentInstance.edit();
    expect(go).toHaveBeenCalledWith(['/expenses', 't1', 'edit']);
  });

  it('edits income in place, including its account and category', () => {
    ledger.listAccounts.and.returnValue(of([]));
    ledger.listCategories.and.returnValue(of([]));
    open({ txn_type: 'income' });
    fixture.componentInstance.edit();
    fixture.componentInstance.form.patchValue({ amount: 200, account_id: 'a2' });
    ledger.updateTransaction.and.returnValue(of(fixture.componentInstance.txn()!));
    fixture.componentInstance.save();
    const sent = ledger.updateTransaction.calls.mostRecent().args[1];
    expect(sent).toEqual(jasmine.objectContaining({ amount: 200, account_id: 'a2', category_id: null }));
    expect(fixture.componentInstance.editing()).toBeFalse();
  });
});
