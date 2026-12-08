import { ComponentFixture, TestBed } from '@angular/core/testing';
import { provideRouter } from '@angular/router';
import { of, throwError } from 'rxjs';

import { LedgerService } from '../../../core/api/ledger.service';
import { AiExpenseComponent } from './ai-expense.component';

describe('AiExpenseComponent', () => {
  let fixture: ComponentFixture<AiExpenseComponent>;
  let ledger: jasmine.SpyObj<LedgerService>;

  beforeEach(async () => {
    ledger = jasmine.createSpyObj<LedgerService>('LedgerService', [
      'getOnboardingStatus',
      'getAiStatus',
      'listAccounts',
      'listCategories',
      'parseExpenseText',
      'createTransaction',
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
    ledger.getAiStatus.and.returnValue(
      of({
        enabled: true,
        llm_reachable: false,
        model: 'qwen2.5:1.5b',
        base_url: 'http://127.0.0.1:11434',
        fallback_heuristic: true,
      }),
    );
    ledger.listAccounts.and.returnValue(
      of([
        {
          id: 'a1',
          name: 'Cash',
          account_type: 'cash',
          currency_code: 'PKR',
          balance: '5000',
          created_at: '2026-01-01T00:00:00Z',
        },
      ]),
    );
    ledger.listCategories.and.returnValue(
      of([{ id: 'c1', name: 'Food', kind: 'expense', icon: null }]),
    );

    await TestBed.configureTestingModule({
      imports: [AiExpenseComponent],
      providers: [provideRouter([]), { provide: LedgerService, useValue: ledger }],
    }).compileComponents();

    fixture = TestBed.createComponent(AiExpenseComponent);
    fixture.detectChanges();
  });

  it('parses text into a confirmable draft', () => {
    ledger.parseExpenseText.and.returnValue(
      of({
        source: 'heuristic',
        raw_text: 'Nayatel 3500 yesterday',
        model: null,
        draft: {
          txn_type: 'expense',
          amount: '3500.00',
          occurred_on: '2026-03-07',
          merchant: 'Nayatel',
          note: null,
          account_id: 'a1',
          account_hint: 'Cash',
          category_id: null,
          category_hint: null,
          confidence: 0.7,
          warnings: ['Used offline heuristic parser.'],
        },
      }),
    );

    const component = fixture.componentInstance;
    component.compose.setValue({ text: 'Nayatel 3500 yesterday' });
    component.parse();

    expect(ledger.parseExpenseText).toHaveBeenCalledWith('Nayatel 3500 yesterday');
    expect(component.step()).toBe('confirm');
    expect(component.form.controls.amount.value).toBe(3500);
    expect(component.form.controls.merchant.value).toBe('Nayatel');
    expect(component.draftMeta()?.source).toBe('heuristic');
  });

  it('saves the confirmed draft via createTransaction', () => {
    ledger.createTransaction.and.returnValue(
      of({
        id: 't1',
        account_id: 'a1',
        category_id: null,
        txn_type: 'expense',
        amount: '3500.00',
        currency_code: 'PKR',
        occurred_on: '2026-03-07',
        note: null,
        merchant: 'Nayatel',
        category_name: null,
        account_name: 'Cash',
        created_at: '2026-03-08T00:00:00Z',
      }),
    );

    const component = fixture.componentInstance;
    component.step.set('confirm');
    component.form.setValue({
      account_id: 'a1',
      category_id: '',
      txn_type: 'expense',
      amount: 3500,
      occurred_on: '2026-03-07',
      merchant: 'Nayatel',
      note: '',
    });
    component.confirm();

    expect(ledger.createTransaction).toHaveBeenCalledWith({
      txn_type: 'expense',
      account_id: 'a1',
      category_id: null,
      amount: 3500,
      occurred_on: '2026-03-07',
      merchant: 'Nayatel',
      note: null,
    });
  });

  it('surfaces parse errors', () => {
    ledger.parseExpenseText.and.returnValue(
      throwError(() => ({ error: { detail: 'Local LLM unreachable' } })),
    );
    const component = fixture.componentInstance;
    component.compose.setValue({ text: 'coffee 200' });
    component.parse();
    expect(component.error()).toBe('Local LLM unreachable');
    expect(component.step()).toBe('compose');
  });
});
