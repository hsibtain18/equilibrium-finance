import { ComponentFixture, TestBed } from '@angular/core/testing';
import { Router, provideRouter } from '@angular/router';
import { of, throwError } from 'rxjs';

import {
  AiDraft,
  IouPublic,
  MerchantMemoryPublic,
  PersonPublic,
  TransactionPublic,
} from '../../../core/api/ledger.models';
import { AiAvailabilityService } from '../../../core/api/ai-availability.service';
import { ApiStatusService } from '../../../core/api/api-status.service';
import { LedgerService } from '../../../core/api/ledger.service';
import { AiExpenseComponent } from './ai-expense.component';

function draft(overrides: Partial<AiDraft>): AiDraft {
  return {
    kind: 'expense',
    amount: '100.00',
    occurred_on: '2026-12-10',
    merchant: null,
    note: null,
    account_id: 'a1',
    account_hint: null,
    to_account_id: null,
    to_account_hint: null,
    category_id: null,
    category_hint: null,
    split_with: [],
    split_mode: null,
    person: null,
    iou_direction: null,
    memory_applied: false,
    confidence: 0.7,
    warnings: [],
    source_text: null,
    ...overrides,
  };
}

const TXN = { id: 't1' } as TransactionPublic;

describe('AiExpenseComponent', () => {
  let fixture: ComponentFixture<AiExpenseComponent>;
  let component: AiExpenseComponent;
  let ledger: jasmine.SpyObj<LedgerService>;

  beforeEach(async () => {
    ledger = jasmine.createSpyObj<LedgerService>('LedgerService', [
      'getOnboardingStatus',
      'getAiQuota',
      'getAiStatus',
      'listAccounts',
      'listCategories',
      'parseExpenseText',
      'createTransaction',
      'createRichExpense',
      'createTransfer',
      'createIou',
      'createPerson',
      'learnMerchant',
      'askLedger',
    ]);
    ledger.getAiQuota.and.returnValue(
      of({
        enforced: true,
        limit: 3,
        used: 1,
        remaining: 2,
        window_hours: 24,
        next_available_at: null,
        slot_free_at: [],
      }),
    );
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
    ledger.getAiStatus.and.returnValue(
      of({
        enabled: true,
        llm_reachable: true,
        model: 'qwen2.5:1.5b',
        base_url: 'http://127.0.0.1:11434',
        fallback_heuristic: true,
      }),
    );
    ledger.listAccounts.and.returnValue(
      of([
        { id: 'a1', name: 'Cash', account_type: 'cash', currency_code: 'PKR', balance: '5000', created_at: '' },
        { id: 'a2', name: 'HBL', account_type: 'bank', currency_code: 'PKR', balance: '9000', created_at: '' },
      ]),
    );
    ledger.listCategories.and.returnValue(
      of([
        { id: 'c1', name: 'Food', kind: 'expense', icon: null },
        { id: 'c2', name: 'Salary', kind: 'income', icon: null },
      ]),
    );
    ledger.learnMerchant.and.returnValue(of({} as MerchantMemoryPublic));

    await TestBed.configureTestingModule({
      imports: [AiExpenseComponent],
      providers: [provideRouter([]), { provide: LedgerService, useValue: ledger }],
    }).compileComponents();

    fixture = TestBed.createComponent(AiExpenseComponent);
    component = fixture.componentInstance;
    spyOn(TestBed.inject(Router), 'navigateByUrl').and.resolveTo(true);
    fixture.detectChanges();
  });

  it('turns AI off when the local model is not responding', () => {
    TestBed.inject(AiAvailabilityService).status.set({
      enabled: true,
      llm_reachable: false,
      model: 'qwen2.5:1.5b',
      base_url: 'http://127.0.0.1:11434',
      fallback_heuristic: true,
    });
    fixture.detectChanges();

    const root = fixture.nativeElement as HTMLElement;
    expect(root.textContent).toContain("isn't responding");
    expect(root.querySelector('form.stack')?.classList.contains('off')).toBeTrue();
    expect((root.querySelector('button[type="submit"]') as HTMLButtonElement).disabled).toBeTrue();
    component.text = 'lunch 850 cash';
    component.parse();
    expect(ledger.parseExpenseText).not.toHaveBeenCalled();
    component.ask('Who owes me?');
    expect(ledger.askLedger).not.toHaveBeenCalled();
  });

  it('turns AI off without a connection', () => {
    TestBed.inject(ApiStatusService).offline.set(true);
    fixture.detectChanges();

    const root = fixture.nativeElement as HTMLElement;
    expect(root.textContent).toContain('needs a connection');
    expect(root.querySelector('.quota')).toBeNull();
    expect((root.querySelector('button[type="submit"]') as HTMLButtonElement).disabled).toBeTrue();
    component.text = 'lunch 850 cash';
    component.parse();
    expect(ledger.parseExpenseText).not.toHaveBeenCalled();
  });

  it('turns writing drafts off once the queries are used up, but not asking', () => {
    component.quota.set({ enforced: true, limit: 3, used: 3, remaining: 0, window_hours: 24, next_available_at: null, slot_free_at: [] });
    component.text = 'lunch 850 cash';
    fixture.detectChanges();

    const root = fixture.nativeElement as HTMLElement;
    expect((root.querySelector('button[type="submit"]') as HTMLButtonElement).disabled).toBeTrue();
    expect(root.querySelector('textarea')?.hasAttribute('disabled')).toBeTrue();
    expect(root.querySelector('.quota.out')?.textContent).toContain('All 3 AI queries used');

    component.tab.set('ask');
    component.question = 'Who owes me?';
    fixture.detectChanges();
    expect(root.querySelector('form.stack')?.classList.contains('off')).toBeFalse();
    expect((root.querySelector('button[type="submit"]') as HTMLButtonElement).disabled).toBeFalse();
  });

  it('parses one line into several editable drafts', () => {
    ledger.parseExpenseText.and.returnValue(
      of({
        source: 'heuristic',
        raw_text: 'lunch 850 and uber 300',
        model: null,
        drafts: [
          draft({ amount: '850.00', merchant: 'lunch', category_id: 'c1' }),
          draft({ amount: '300.00', merchant: 'uber' }),
        ],
      }),
    );
    component.text = 'lunch 850 and uber 300';
    component.parse();
    fixture.detectChanges();

    expect(ledger.parseExpenseText).toHaveBeenCalledWith('lunch 850 and uber 300');
    expect(component.step()).toBe('confirm');
    expect(component.drafts().map((d) => d.amount)).toEqual([850, 300]);
    expect(fixture.nativeElement.querySelectorAll('article.draft').length).toBe(2);
    expect(component.canConfirm()).toBeTrue();
  });

  it('saves expense then learns merchant, and creates new split people once', async () => {
    ledger.createTransaction.and.returnValue(of(TXN));
    ledger.createRichExpense.and.returnValue(of(TXN));
    ledger.createPerson.and.returnValue(of({ id: 'p-new', display_name: 'Hamza' } as PersonPublic));
    ledger.parseExpenseText.and.returnValue(
      of({
        source: 'heuristic',
        raw_text: '',
        model: null,
        drafts: [
          draft({ amount: '850.00', merchant: 'KFC', category_id: 'c1' }),
          draft({
            amount: '3000.00',
            merchant: 'Dinner',
            split_with: [
              { person_id: 'p1', name: 'Ali' },
              { person_id: null, name: 'Hamza' },
            ],
            split_mode: 'equal',
          }),
        ],
      }),
    );
    component.text = 'kfc 850; dinner 3000 split with Ali and Hamza';
    component.parse();
    expect(component.myShare(component.drafts()[1])).toBe(1000);

    await component.confirmAll();

    expect(ledger.createTransaction).toHaveBeenCalledWith(
      jasmine.objectContaining({ txn_type: 'expense', account_id: 'a1', amount: 850, merchant: 'KFC', category_id: 'c1' }),
    );
    expect(ledger.learnMerchant).toHaveBeenCalledWith({ merchant: 'KFC', category_id: 'c1', account_id: 'a1' });
    expect(ledger.createPerson).toHaveBeenCalledOnceWith({ display_name: 'Hamza' });
    expect(ledger.createRichExpense).toHaveBeenCalledWith(
      jasmine.objectContaining({
        split_mode: 'equal',
        amount: 3000,
        splits: [
          { person_id: null, is_payer: false },
          { person_id: 'p1', is_payer: false },
          { person_id: 'p-new', is_payer: false },
        ],
      }),
    );
    expect(component.drafts().every((d) => d.saved)).toBeTrue();
  });

  it('saves transfers and IOUs through their own APIs', async () => {
    ledger.createTransfer.and.returnValue(of(TXN));
    ledger.createIou.and.returnValue(of({ id: 'i1' } as IouPublic));
    ledger.parseExpenseText.and.returnValue(
      of({
        source: 'llm',
        raw_text: '',
        model: 'qwen2.5:1.5b',
        drafts: [
          draft({ kind: 'transfer', amount: '2000.00', account_id: 'a2', to_account_id: 'a1' }),
          draft({ kind: 'iou', amount: '500.00', account_id: null, person: { person_id: 'p1', name: 'Ali' }, iou_direction: 'they_owe' }),
        ],
      }),
    );
    component.text = 'HBL to cash 2000, Ali owes me 500';
    component.parse();
    await component.confirmAll();

    expect(ledger.createTransfer).toHaveBeenCalledWith(
      jasmine.objectContaining({ from_account_id: 'a2', to_account_id: 'a1', amount: 2000 }),
    );
    expect(ledger.createIou).toHaveBeenCalledWith(
      jasmine.objectContaining({ person_id: 'p1', direction: 'they_owe', amount: 500 }),
    );
    expect(ledger.learnMerchant).not.toHaveBeenCalled();
  });

  it('blocks confirm when a transfer uses the same account twice', () => {
    ledger.parseExpenseText.and.returnValue(
      of({ source: 'heuristic', raw_text: '', model: null, drafts: [draft({ kind: 'transfer', to_account_id: 'a1' })] }),
    );
    component.text = 'transfer 100';
    component.parse();
    expect(component.validationError(component.drafts()[0])).toContain('differ');
    expect(component.canConfirm()).toBeFalse();
  });

  it('keeps failed items for retry and shows the error', async () => {
    ledger.createTransaction.and.returnValue(throwError(() => ({ status: 400, error: { detail: 'Category not found' } })));
    ledger.parseExpenseText.and.returnValue(
      of({ source: 'heuristic', raw_text: '', model: null, drafts: [draft({ merchant: 'x' })] }),
    );
    component.text = 'x 100';
    component.parse();
    await component.confirmAll();
    expect(component.drafts()[0].saved).toBeFalse();
    expect(component.drafts()[0].error).toBe('Category not found');
    expect(component.error()).toContain('not saved');
  });

  it('surfaces parse errors', () => {
    ledger.parseExpenseText.and.returnValue(throwError(() => ({ error: { detail: 'Only transactions or splits' } })));
    component.text = 'quantum 200';
    component.parse();
    expect(component.error()).toBe('Only transactions or splits');
    expect(component.step()).toBe('compose');
  });

  it('asks the ledger and renders the answer', () => {
    ledger.askLedger.and.returnValue(
      of({
        intent: 'owed_to_me',
        answer: 'People owe you Rs 500: Sara Rs 500.',
        period_label: null,
        date_from: null,
        date_to: null,
        total: '500',
        rows: [{ label: 'Sara', amount: '500', detail: null }],
        source: 'rules',
      }),
    );
    component.tab.set('ask');
    component.ask('Who owes me?');
    fixture.detectChanges();
    expect(ledger.askLedger).toHaveBeenCalledWith('Who owes me?');
    expect(fixture.nativeElement.querySelector('.answer-text').textContent).toContain('Rs 500');
  });
});
