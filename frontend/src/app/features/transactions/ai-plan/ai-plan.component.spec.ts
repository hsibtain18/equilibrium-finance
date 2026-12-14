import { ComponentFixture, TestBed } from '@angular/core/testing';
import { provideRouter } from '@angular/router';
import { of, throwError } from 'rxjs';

import { AccountPublic, AiQuota, PlanResponse, SampleQuery } from '../../../core/api/ledger.models';
import { LedgerService } from '../../../core/api/ledger.service';
import { AiPlanComponent } from './ai-plan.component';

const quota = (used: number): AiQuota => ({
  enforced: true,
  limit: 3,
  used,
  remaining: 3 - used,
  window_hours: 24,
  next_available_at: used >= 3 ? new Date(Date.now() + 5 * 3600_000).toISOString() : null,
  slot_free_at: [],
});

const samples: SampleQuery[] = [
  { id: 'a', level: 'simple', title: 'Lunch', text: 'lunch 800', steps: ['add_transaction'], note: null, example_json: {} },
  {
    id: 'b',
    level: 'nested',
    title: 'Account then split',
    text: 'create HBL, dinner 5000 split with Ali',
    steps: ['create_account', 'add_transaction'],
    note: 'Two steps in one query.',
    example_json: {},
  },
];

function plan(over: Partial<PlanResponse> = {}): PlanResponse {
  return {
    kind: 'write',
    steps: [
      { index: 1, type: 'create_account', summary: 'Create bank account “HBL”', status: 'preview', warnings: [], issues: [], split: [], id: null, result: null },
      {
        index: 2,
        type: 'add_transaction',
        summary: 'Add expense Rs 5,000',
        status: 'preview',
        warnings: [],
        issues: [],
        split: [
          { name: 'You', amount: '2500.00', is_you: true, is_new_friend: false },
          { name: 'Ali', amount: '2500.00', is_you: false, is_new_friend: true },
        ],
        id: null,
        result: null,
      },
    ],
    actions: [
      { type: 'create_account', name: 'HBL' },
      { type: 'add_transaction', amount: 5000 },
    ],
    deferred: [],
    warnings: [],
    can_apply: true,
    quota: quota(1),
    model: 'm',
    prompt_tokens: 1,
    completion_tokens: 1,
    ...over,
  };
}

describe('AiPlanComponent', () => {
  let fixture: ComponentFixture<AiPlanComponent>;
  let c: AiPlanComponent;
  let ledger: jasmine.SpyObj<LedgerService>;

  function setup(q: AiQuota = quota(0)): void {
    ledger = jasmine.createSpyObj<LedgerService>('LedgerService', [
      'getAiQuota',
      'getAiSamples',
      'listAccounts',
      'planText',
      'previewPlan',
      'applyPlan',
    ]);
    ledger.getAiQuota.and.returnValue(of(q));
    ledger.getAiSamples.and.returnValue(of(samples));
    ledger.listAccounts.and.returnValue(
      of([{ id: 'a1', name: 'Cash', account_type: 'cash', currency_code: 'PKR', balance: 0, created_at: '' } as AccountPublic]),
    );
    TestBed.configureTestingModule({
      imports: [AiPlanComponent],
      providers: [provideRouter([]), { provide: LedgerService, useValue: ledger }],
    });
    fixture = TestBed.createComponent(AiPlanComponent);
    c = fixture.componentInstance;
    fixture.detectChanges();
  }

  it('shows how many AI queries are left and groups the suggested queries', () => {
    setup(quota(1));
    const el: HTMLElement = fixture.nativeElement;
    expect(el.querySelector('.quota')?.textContent).toContain('2 of 3 AI queries left');
    expect(el.textContent).toContain('Several steps in one query');
    expect(el.querySelectorAll('.chip.example').length).toBe(2);
  });

  it('fills the box from a suggestion and shows its note', () => {
    setup();
    c.useSample(samples[1]);
    fixture.detectChanges();
    expect(c.text).toBe('create HBL, dinner 5000 split with Ali');
    expect(fixture.nativeElement.textContent).toContain('Two steps in one query.');
  });

  it('blocks the form with a wait time once all three queries are used', () => {
    setup(quota(3));
    const el: HTMLElement = fixture.nativeElement;
    expect(c.blocked()).toBeTrue();
    expect(el.querySelector('.quota')?.textContent).toMatch(/All 3 AI queries used\. Next one in/);
    c.text = 'lunch 500';
    c.run();
    expect(ledger.planText).not.toHaveBeenCalled();
  });

  it('turns one text into a multi-step preview and forgets the typed text', () => {
    setup();
    ledger.planText.and.returnValue(of(plan()));
    c.text = 'create HBL, dinner 5000 split with Ali';
    c.run();
    fixture.detectChanges();
    expect(c.text).toBe('');
    expect(c.quota()?.used).toBe(1);
    const el: HTMLElement = fixture.nativeElement;
    expect(el.querySelectorAll('li.step').length).toBe(2);
    expect(el.textContent).toContain('Ali (new friend)');
    expect(el.querySelector('pre')?.textContent).toContain('create_account');
  });

  it('hands a leftover question back as its own query instead of running it', () => {
    setup();
    ledger.planText.and.returnValue(of(plan({ deferred: ['how much did I spend at Khaadi?'] })));
    c.text = 'create HBL ... also how much did I spend at Khaadi?';
    c.run();
    fixture.detectChanges();
    expect(fixture.nativeElement.querySelector('.deferred')?.textContent).toContain('Khaadi');
    c.useDeferred('how much did I spend at Khaadi?');
    expect(c.plan()).toBeNull();
    expect(c.text).toBe('how much did I spend at Khaadi?');
  });

  it('shows the server message and refreshes the count when the text is off topic', () => {
    setup();
    ledger.planText.and.returnValue(
      throwError(() => ({ status: 422, error: { detail: 'Not about money. It still counted as one of your 3 AI queries (2 left).' } })),
    );
    ledger.getAiQuota.and.returnValue(of(quota(1)));
    c.text = 'what is a quantum computer';
    c.run();
    fixture.detectChanges();
    expect(c.error()).toContain('still counted');
    expect(c.quota()?.used).toBe(1);
  });

  it('lets the user pick an account for a step without asking the model again', () => {
    setup();
    const needs = plan({
      can_apply: false,
      steps: [
        {
          index: 1,
          type: 'add_transaction',
          summary: 'Add expense Rs 800',
          status: 'preview',
          warnings: [],
          issues: ['Choose the account for this step.'],
          split: [],
          id: null,
          result: null,
        },
      ],
      actions: [{ type: 'add_transaction', amount: 800 }],
    });
    ledger.planText.and.returnValue(of(needs));
    ledger.previewPlan.and.returnValue(of(plan({ steps: [{ ...needs.steps[0], issues: [] }], can_apply: true })));
    c.text = 'lunch 800';
    c.run();
    expect(c.needsAccount(needs.steps[0])).toBeTrue();
    c.chooseAccount(needs.steps[0], 'a1');
    expect(ledger.previewPlan).toHaveBeenCalledWith([{ type: 'add_transaction', amount: 800, account: 'Cash', account_ref: undefined }]);
    expect(ledger.planText).toHaveBeenCalledTimes(1);
    expect(c.plan()?.can_apply).toBeTrue();
  });

  it('saves the plan by sending the validated JSON, not the text', () => {
    setup();
    ledger.planText.and.returnValue(of(plan()));
    ledger.applyPlan.and.returnValue(
      of({ applied: 2, failed: false, steps: plan().steps.map((s) => ({ ...s, status: 'done' as const })) }),
    );
    c.text = 'create HBL, dinner 5000 split with Ali';
    c.run();
    c.apply();
    expect(ledger.applyPlan).toHaveBeenCalledWith(plan().actions);
    fixture.detectChanges();
    expect(fixture.nativeElement.textContent).toContain('Saved');
  });

  it('does not offer Save for a question and shows the answer from the ledger', () => {
    setup();
    ledger.planText.and.returnValue(
      of(
        plan({
          kind: 'query',
          can_apply: false,
          steps: [
            {
              index: 1,
              type: 'query_transactions',
              summary: 'You spent Rs 2,000 at Khaadi (2 transaction(s))',
              status: 'done',
              warnings: [],
              issues: [],
              split: [],
              id: null,
              result: { total: '2000', count: 2, rows: [{ date: '2026-12-05', label: 'Khaadi', amount: '1200' }] },
            },
          ],
        }),
      ),
    );
    c.text = 'how much at Khaadi';
    c.run();
    fixture.detectChanges();
    const el: HTMLElement = fixture.nativeElement;
    expect(el.querySelector('.answer-text')?.textContent).toContain('Rs 2,000');
    expect(el.querySelector('.eq-cta-primary')).toBeNull();
  });
});
