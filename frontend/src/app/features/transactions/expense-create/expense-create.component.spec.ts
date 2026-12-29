import { ComponentFixture, TestBed } from '@angular/core/testing';
import { By } from '@angular/platform-browser';
import { ActivatedRoute, Router, convertToParamMap, provideRouter } from '@angular/router';
import { of, throwError } from 'rxjs';

import { CategoryMatch, OnboardingStatus, SplitLine, TransactionPublic } from '../../../core/api/ledger.models';
import { LedgerService } from '../../../core/api/ledger.service';
import { AuthService } from '../../../core/auth/auth.service';
import { LocalOfflineDraft } from '../../../core/offline/offline-db';
import { OfflineSyncService } from '../../../core/offline/offline-sync.service';
import { ExpenseCreateComponent } from './expense-create.component';
import { SplitItemsComponent } from './split-items/split-items.component';

describe('ExpenseCreateComponent split', () => {
  let fixture: ComponentFixture<ExpenseCreateComponent>;
  let c: ExpenseCreateComponent;
  let ledger: jasmine.SpyObj<LedgerService>;
  let offline: jasmine.SpyObj<OfflineSyncService>;

  const friends = ['p1', 'p2', 'p3', 'p4', 'p5', 'p6'];

  beforeEach(() => {
    ledger = jasmine.createSpyObj('LedgerService', [
      'getOnboardingStatus',
      'listAccounts',
      'listCategories',
      'listPeople',
      'listGroups',
      'createRichExpense',
      'searchMerchants',
      'matchCategory',
      'getTransaction',
      'listSplits',
      'updateTransaction',
      'getAiStatus',
    ]);
    offline = jasmine.createSpyObj<OfflineSyncService>('OfflineSyncService', ['enqueueRichExpense']);
    offline.enqueueRichExpense.and.returnValue(of({ id: 'd1' } as LocalOfflineDraft));
    ledger.getAiStatus.and.returnValue(
      of({
        enabled: true,
        llm_reachable: false,
        model: 'qwen2.5:1.5b',
        base_url: 'http://127.0.0.1:11434',
        fallback_heuristic: true,
      }),
    );
    ledger.getOnboardingStatus.and.returnValue(of({ sample_data_active: false } as OnboardingStatus));
    ledger.listAccounts.and.returnValue(
      of([{ id: 'a1', name: 'Cash', account_type: 'cash', currency_code: 'PKR', balance: 0, created_at: '' }]),
    );
    ledger.listCategories.and.returnValue(of([]));
    ledger.listPeople.and.returnValue(
      of(friends.map((id) => ({ id, display_name: id.toUpperCase() }) as never)),
    );
    ledger.listGroups.and.returnValue(of([]));
    ledger.searchMerchants.and.returnValue(of([]));
    ledger.matchCategory.and.returnValue(of({ category_id: null } as CategoryMatch));
    ledger.createRichExpense.and.returnValue(of({ id: 't1' } as TransactionPublic));

    TestBed.configureTestingModule({
      imports: [ExpenseCreateComponent],
      providers: [
        provideRouter([]),
        { provide: LedgerService, useValue: ledger },
        { provide: OfflineSyncService, useValue: offline },
        { provide: AuthService, useValue: { currentUser: () => null } },
      ],
    });
    fixture = TestBed.createComponent(ExpenseCreateComponent);
    c = fixture.componentInstance;
    fixture.detectChanges();
    c.form.patchValue({ amount: 7000 });
    friends.forEach((id) => c.split.togglePending(id, true));
    c.split.addPending();
  });

  it('shows an error with retry (not an empty list) when friends fail to load', () => {
    ledger.listPeople.and.returnValue(throwError(() => new Error('boom')));
    c.split.loadPeople();
    expect(c.split.peopleState()).toBe('error');
    ledger.listPeople.and.returnValue(of([]));
    c.split.loadPeople();
    expect(c.split.peopleState()).toBe('ready');
  });

  it('starts equal with nothing unsettled', () => {
    expect(c.split.keys().length).toBe(7);
    expect(c.split.amounts()['me']).toBe(1000);
    expect(c.split.unsettled()).toBe(0);
    expect(c.split.isCustom()).toBeFalse();
  });

  it('starts with an empty amount, not 0', () => {
    const fresh = TestBed.createComponent(ExpenseCreateComponent).componentInstance;
    expect(fresh.form.controls.amount.value).toBeNull();
  });

  it('keeps everyone else\'s amount when a person is removed, leaving it unsettled and blocking save', () => {
    expect(c.split.splitIncomplete()).toBeFalse();
    c.split.removePerson('p1');
    expect(c.split.keys().length).toBe(6);
    expect(c.split.unsettled()).toBe(1000);
    expect(c.split.splitIncomplete()).toBeTrue();
    c.split.settleRest();
    expect(c.split.unsettled()).toBe(0);
    expect(c.split.splitIncomplete()).toBeFalse();
  });

  it('filters the friend picker by name and hides people already added', () => {
    c.split.openPicker();
    expect(c.split.pickable().some((p) => p.id === 'p1')).toBeFalse();
    c.split.pickerQuery.set('zzz');
    expect(c.split.pickable().length).toBe(0);
  });

  it('shows the difference as unsettled as soon as one amount is lowered', () => {
    c.split.editAmount('p1', '500');
    expect(c.split.unsettled()).toBe(500);
    expect(c.split.isCustom()).toBeTrue();
  });

  it('settles the rest without touching the edited amounts', () => {
    c.split.editAmount('p1', '500');
    c.split.editAmount('p2', '1500');
    expect(c.split.unsettled()).toBe(0);
    c.split.editAmount('p3', '0');
    expect(c.split.unsettled()).toBe(1000);

    c.split.settleRest();

    const a = c.split.amounts();
    expect(a['p1']).toBe(500);
    expect(a['p2']).toBe(1500);
    expect(a['p3']).toBe(0);
    // remaining 5000 over the 4 untouched (me, p4, p5, p6)
    expect(a['me']).toBe(1250);
    expect(a['p4']).toBe(1250);
    expect(a['p6']).toBe(1250);
    expect(c.split.unsettled()).toBe(0);
  });

  it('refuses to save while the split does not add up, then saves exact amounts', () => {
    c.split.editAmount('p1', '500');
    c.submit();
    expect(ledger.createRichExpense).not.toHaveBeenCalled();
    expect(c.error()).toContain('does not add up');

    c.split.settleRest();
    c.submit();
    const call = ledger.createRichExpense.calls.mostRecent().args[0];
    expect(call.split_mode).toBe('exact');
    const total = (call.splits ?? []).reduce((s, x) => s + Number(x.amount ?? 0), 0);
    expect(Math.round(total * 100) / 100).toBe(7000);
    expect(call.splits?.find((x) => x.person_id === 'p1')?.amount).toBe(500);
  });

  it('sends the cash a co-payer actually handed over, and leaves it out when blank', () => {
    c.split.togglePayer('p1', true);
    c.split.setPaid('p1', '800');
    c.split.togglePayer('p2', true);
    c.submit();
    const call = ledger.createRichExpense.calls.mostRecent().args[0];
    expect(call.splits?.find((x) => x.person_id === 'p1')?.paid_amount).toBe(800);
    expect(call.splits?.find((x) => x.person_id === 'p2')?.paid_amount).toBeUndefined();
    expect(call.splits?.find((x) => x.person_id === 'p3')?.paid_amount).toBeUndefined();
  });

  it('percent mode: edits percents, settles the rest to 100, saves percent lines', () => {
    c.split.setMode('percent');
    c.split.editAmount('p1', '40');
    expect(c.split.unsettled()).toBeCloseTo(-25.71, 1); // 40 + 6 × 14.29 = 125.71
    c.split.settleRest();
    expect(c.split.values()['p1']).toBe(40);
    expect(c.split.unsettled()).toBe(0);
    expect(c.split.amounts()['p1']).toBe(2800);
    c.submit();
    const call = ledger.createRichExpense.calls.mostRecent().args[0];
    expect(call.split_mode).toBe('percent');
    expect(call.splits?.find((x) => x.person_id === 'p1')?.percent).toBe(40);
  });

  it('shares mode: amounts follow share counts and never go unsettled', () => {
    c.split.setMode('shares');
    c.split.editAmount('p1', '2');
    expect(c.split.unsettled()).toBe(0);
    expect(c.split.amounts()['p1']).toBe(1750); // 2 of 8 shares
    expect(c.split.amounts()['me']).toBe(875);
    c.split.editAmount('p2', '0');
    c.submit();
    const call = ledger.createRichExpense.calls.mostRecent().args[0];
    expect(call.split_mode).toBe('shares');
    expect(call.splits?.some((x) => x.person_id === 'p2')).toBeFalse();
    expect(call.splits?.find((x) => x.person_id === 'p1')?.shares).toBe(2);
  });

  it('works out the split from the items, with tax and tip in proportion', () => {
    ['p3', 'p4', 'p5', 'p6'].forEach((id) => c.split.removePerson(id));
    fixture.detectChanges();
    const items: SplitItemsComponent = fixture.debugElement.query(By.directive(SplitItemsComponent)).componentInstance;
    items.editItem(0, { name: 'Steak', price: 600 });
    items.toggleItemPerson(0, 'p1');
    items.addItem();
    items.editItem(1, { name: 'Water', price: 300 }); // nobody ticked: shared by all three
    items.extra.set(90);
    items.applyItems();

    expect(c.form.controls.amount.value).toBe(990);
    expect(c.split.amounts()).toEqual({ me: 110, p1: 770, p2: 110 });
    expect(c.split.splitIncomplete()).toBeFalse();
    c.submit();
    expect(ledger.createRichExpense.calls.mostRecent().args[0].split_mode).toBe('exact');
  });

  it('resets to an equal split when Equal is picked', () => {
    c.split.editAmount('p1', '500');
    c.split.setMode('equal');
    expect(c.split.isCustom()).toBeFalse();
    expect(c.split.unsettled()).toBe(0);
  });
  it('keeps a split expense on the phone when there is no connection, then syncs it later', () => {
    ledger.createRichExpense.and.returnValue(throwError(() => ({ status: 0 })));
    c.form.patchValue({ account_id: 'a1' });
    c.submit();
    expect(offline.enqueueRichExpense).toHaveBeenCalledTimes(1);
    const queued = offline.enqueueRichExpense.calls.mostRecent().args[0];
    expect(queued.amount).toBe(7000);
    expect(queued.splits?.length).toBe(7);
    expect(c.error()).toBeNull();
    expect(c.submitting()).toBeFalse();
  });

  it('does not queue when the server rejects the expense', () => {
    ledger.createRichExpense.and.returnValue(
      throwError(() => ({ status: 400, error: { detail: 'Split amounts must equal expense amount' } })),
    );
    c.form.patchValue({ account_id: 'a1' });
    c.submit();
    expect(offline.enqueueRichExpense).not.toHaveBeenCalled();
    expect(c.error()).toContain('Split amounts');
  });

  describe('editing a saved expense', () => {
    const line = { owes: '0', iou_status: 'open', iou_remaining: '20', iou_direction: 'they_owe' };
    const saved = {
      id: 't9', account_id: 'a1', category_id: null, group_id: null, txn_type: 'expense', amount: '80.00',
      currency_code: 'PKR', occurred_on: '2026-12-20', note: null, merchant: 'Dinner', tags: null,
      receipt_url: '/api/v1/receipts/x.png', category_name: null, account_name: 'Cash', created_at: '', can_edit: true,
    } as TransactionPublic;
    const me: SplitLine = { ...line, person_id: null, name: 'You', is_you: true, is_owner: true, share_type: 'equal', shares: 1, amount: '40', paid: '0' };
    // Not in the friends list any more.
    const old: SplitLine = { ...line, person_id: 'gone', name: 'Old Friend', is_you: false, share_type: 'equal', shares: 1, amount: '40', paid: '20', is_payer: true };

    function edit(lines: SplitLine[], txn = saved): ExpenseCreateComponent {
      ledger.getTransaction.and.returnValue(of(txn));
      ledger.listSplits.and.returnValue(of(lines));
      ledger.updateTransaction.and.returnValue(of(txn));
      const params = convertToParamMap({ id: 't9' });
      TestBed.overrideProvider(ActivatedRoute, {
        useValue: { snapshot: { paramMap: params, queryParamMap: convertToParamMap({}) } },
      });
      fixture = TestBed.createComponent(ExpenseCreateComponent);
      fixture.detectChanges();
      return fixture.componentInstance;
    }

    beforeEach(() => {
      TestBed.resetTestingModule();
      TestBed.configureTestingModule({
        imports: [ExpenseCreateComponent],
        providers: [
          provideRouter([]),
          { provide: LedgerService, useValue: ledger },
          { provide: OfflineSyncService, useValue: offline },
          { provide: AuthService, useValue: { currentUser: () => null } },
          { provide: ActivatedRoute, useValue: null },
        ],
      });
    });

    it('fills in the split, who paid and people who left the friends list, then saves the change', () => {
      const e = edit([me, old]);
      const go = spyOn(TestBed.inject(Router), 'navigate').and.resolveTo(true);
      const html = (fixture.nativeElement as HTMLElement).textContent ?? '';
      expect(html).toContain('Edit expense');
      expect(html).toContain('Old Friend');
      expect(e.split.splitMode()).toBe('equal');
      expect(e.split.paidText('gone')).toBe('20');

      e.form.patchValue({ amount: 100 });
      e.submit();
      expect(ledger.createRichExpense).not.toHaveBeenCalled();
      const [id, sent] = ledger.updateTransaction.calls.mostRecent().args;
      expect(id).toBe('t9');
      expect(sent.amount).toBe(100);
      expect(sent.split_mode).toBe('equal');
      expect(sent.splits?.find((x) => x.person_id === 'gone')?.paid_amount).toBe(20);
      expect('receipt_url' in sent).toBeFalse(); // an uploaded receipt stays as it is
      expect(go).toHaveBeenCalledWith(['/transactions', 't9'], { replaceUrl: true });
    });

    it('brings a custom split back as amounts and can stop splitting', () => {
      const e = edit([{ ...me, share_type: 'exact', amount: '50' }, { ...old, share_type: 'exact', amount: '30' }]);
      expect(e.split.amounts()).toEqual({ me: 50, gone: 30 });
      expect(e.split.splitIncomplete()).toBeFalse();
      e.split.removePerson('gone');
      e.submit();
      expect(ledger.updateTransaction.calls.mostRecent().args[1].splits).toEqual([]);
    });

    it('leaves the split out for an expense that never had one', () => {
      edit([]).submit();
      expect('splits' in ledger.updateTransaction.calls.mostRecent().args[1]).toBeFalse();
    });

    it("sends you back to the details of a friend's expense", () => {
      const go = spyOn(Router.prototype, 'navigate').and.resolveTo(true);
      edit([], { ...saved, can_edit: false });
      expect(go).toHaveBeenCalledWith(['/transactions', 't9'], { replaceUrl: true });
    });
  });
});
