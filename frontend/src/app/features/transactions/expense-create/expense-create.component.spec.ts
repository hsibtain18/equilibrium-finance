import { ComponentFixture, TestBed } from '@angular/core/testing';
import { provideRouter } from '@angular/router';
import { of, throwError } from 'rxjs';

import { OnboardingStatus, TransactionPublic } from '../../../core/api/ledger.models';
import { LedgerService } from '../../../core/api/ledger.service';
import { LocalOfflineDraft } from '../../../core/offline/offline-db';
import { OfflineSyncService } from '../../../core/offline/offline-sync.service';
import { ExpenseCreateComponent } from './expense-create.component';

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
    ledger.createRichExpense.and.returnValue(of({ id: 't1' } as TransactionPublic));

    TestBed.configureTestingModule({
      imports: [ExpenseCreateComponent],
      providers: [
        provideRouter([]),
        { provide: LedgerService, useValue: ledger },
        { provide: OfflineSyncService, useValue: offline },
      ],
    });
    fixture = TestBed.createComponent(ExpenseCreateComponent);
    c = fixture.componentInstance;
    fixture.detectChanges();
    c.form.patchValue({ amount: 7000 });
    friends.forEach((id) => c.togglePending(id, true));
    c.addPending();
  });

  it('shows an error with retry (not an empty list) when friends fail to load', () => {
    ledger.listPeople.and.returnValue(throwError(() => new Error('boom')));
    c.loadPeople();
    expect(c.peopleState()).toBe('error');
    ledger.listPeople.and.returnValue(of([]));
    c.loadPeople();
    expect(c.peopleState()).toBe('ready');
  });

  it('starts equal with nothing unsettled', () => {
    expect(c.keys().length).toBe(7);
    expect(c.amounts()['me']).toBe(1000);
    expect(c.unsettled()).toBe(0);
    expect(c.isCustom()).toBeFalse();
  });

  it('starts with an empty amount, not 0', () => {
    const fresh = TestBed.createComponent(ExpenseCreateComponent).componentInstance;
    expect(fresh.form.controls.amount.value).toBeNull();
  });

  it('keeps everyone else\'s amount when a person is removed, leaving it unsettled and blocking save', () => {
    expect(c.splitIncomplete()).toBeFalse();
    c.removePerson('p1');
    expect(c.keys().length).toBe(6);
    expect(c.unsettled()).toBe(1000);
    expect(c.splitIncomplete()).toBeTrue();
    c.settleRest();
    expect(c.unsettled()).toBe(0);
    expect(c.splitIncomplete()).toBeFalse();
  });

  it('filters the friend picker by name and hides people already added', () => {
    c.openPicker();
    expect(c.pickable().some((p) => p.id === 'p1')).toBeFalse();
    c.pickerQuery.set('zzz');
    expect(c.pickable().length).toBe(0);
  });

  it('shows the difference as unsettled as soon as one amount is lowered', () => {
    c.editAmount('p1', '500');
    expect(c.unsettled()).toBe(500);
    expect(c.isCustom()).toBeTrue();
  });

  it('settles the rest without touching the edited amounts', () => {
    c.editAmount('p1', '500');
    c.editAmount('p2', '1500');
    expect(c.unsettled()).toBe(0);
    c.editAmount('p3', '0');
    expect(c.unsettled()).toBe(1000);

    c.settleRest();

    const a = c.amounts();
    expect(a['p1']).toBe(500);
    expect(a['p2']).toBe(1500);
    expect(a['p3']).toBe(0);
    // remaining 5000 over the 4 untouched (me, p4, p5, p6)
    expect(a['me']).toBe(1250);
    expect(a['p4']).toBe(1250);
    expect(a['p6']).toBe(1250);
    expect(c.unsettled()).toBe(0);
  });

  it('refuses to save while the split does not add up, then saves exact amounts', () => {
    c.editAmount('p1', '500');
    c.submit();
    expect(ledger.createRichExpense).not.toHaveBeenCalled();
    expect(c.error()).toContain('does not add up');

    c.settleRest();
    c.submit();
    const call = ledger.createRichExpense.calls.mostRecent().args[0];
    expect(call.split_mode).toBe('exact');
    const total = (call.splits ?? []).reduce((s, x) => s + Number(x.amount ?? 0), 0);
    expect(Math.round(total * 100) / 100).toBe(7000);
    expect(call.splits?.find((x) => x.person_id === 'p1')?.amount).toBe(500);
  });

  it('sends the cash a co-payer actually handed over, and leaves it out when blank', () => {
    c.togglePayer('p1', true);
    c.setPaid('p1', '800');
    c.togglePayer('p2', true);
    c.submit();
    const call = ledger.createRichExpense.calls.mostRecent().args[0];
    expect(call.splits?.find((x) => x.person_id === 'p1')?.paid_amount).toBe(800);
    expect(call.splits?.find((x) => x.person_id === 'p2')?.paid_amount).toBeUndefined();
    expect(call.splits?.find((x) => x.person_id === 'p3')?.paid_amount).toBeUndefined();
  });

  it('percent mode: edits percents, settles the rest to 100, saves percent lines', () => {
    c.setMode('percent');
    c.editAmount('p1', '40');
    expect(c.unsettled()).toBeCloseTo(-25.71, 1); // 40 + 6 × 14.29 = 125.71
    c.settleRest();
    expect(c.values()['p1']).toBe(40);
    expect(c.unsettled()).toBe(0);
    expect(c.amounts()['p1']).toBe(2800);
    c.submit();
    const call = ledger.createRichExpense.calls.mostRecent().args[0];
    expect(call.split_mode).toBe('percent');
    expect(call.splits?.find((x) => x.person_id === 'p1')?.percent).toBe(40);
  });

  it('shares mode: amounts follow share counts and never go unsettled', () => {
    c.setMode('shares');
    c.editAmount('p1', '2');
    expect(c.unsettled()).toBe(0);
    expect(c.amounts()['p1']).toBe(1750); // 2 of 8 shares
    expect(c.amounts()['me']).toBe(875);
    c.editAmount('p2', '0');
    c.submit();
    const call = ledger.createRichExpense.calls.mostRecent().args[0];
    expect(call.split_mode).toBe('shares');
    expect(call.splits?.some((x) => x.person_id === 'p2')).toBeFalse();
    expect(call.splits?.find((x) => x.person_id === 'p1')?.shares).toBe(2);
  });

  it('resets to an equal split when Equal is picked', () => {
    c.editAmount('p1', '500');
    c.setMode('equal');
    expect(c.isCustom()).toBeFalse();
    expect(c.unsettled()).toBe(0);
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
});
