import { ComponentFixture, TestBed } from '@angular/core/testing';
import { provideRouter } from '@angular/router';
import { Subject, of } from 'rxjs';

import { BudgetPublic, SavingsPublic } from '../../core/api/ledger.models';
import { LedgerService } from '../../core/api/ledger.service';
import { AuthService } from '../../core/auth/auth.service';
import { ThemeService } from '../../core/theme/theme.service';
import { HomeComponent } from './home.component';

describe('HomeComponent', () => {
  let fixture: ComponentFixture<HomeComponent>;

  beforeEach(async () => {
    await TestBed.configureTestingModule({
      imports: [HomeComponent],
      providers: [
        provideRouter([]),
        {
          provide: AuthService,
          useValue: {
            loadMe: () => of({ id: 'u1', email: 'demo@example.com', full_name: 'Demo User' }),
            getUserId: () => 'u1',
            currentUser: () => ({ id: 'u1' }),
            logout: () => undefined,
          },
        },
        {
          provide: LedgerService,
          useValue: {
            changed: new Subject<void>(),
            sampleCleared: new Subject<unknown>(),
            getHomeSummary: () =>
              of({
                spendable_today: '1500',
                currency_code: 'PKR',
                accounts: [
                  {
                    id: 'a1',
                    name: 'Cash',
                    account_type: 'cash',
                    currency_code: 'PKR',
                    balance: '1500',
                    created_at: '2026-01-01T00:00:00Z',
                  },
                ],
                recent_transactions: [],
              }),
            getSettings: () =>
              of({
                hide_balances: false,
                display_name: 'Demo User',
                phone: null,
                city: null,
                email: 'demo@example.com',
              }),
            updateSettings: () =>
              of({
                hide_balances: true,
                display_name: 'Demo User',
                phone: null,
                city: null,
                email: 'demo@example.com',
              }),
            getOnboardingStatus: () =>
              of({
                tutorial_completed: false,
                sample_data_active: false,
                sample_country_code: null,
                has_accounts: false,
                has_transactions: false,
                is_empty: true,
                show_sample_clear_prompt: false,
              }),
            completeTutorial: () =>
              of({
                tutorial_completed: true,
                sample_data_active: false,
                sample_country_code: null,
                has_accounts: false,
                has_transactions: false,
                is_empty: true,
                show_sample_clear_prompt: false,
              }),
            listBudgets: () => of([]),
            listIous: () => of([]),
            listFriendRecordedDebts: () => of([]),
            listSavings: () => of([]),
            getAiNudges: () => of([]),
            getAiStatus: () =>
              of({
                enabled: true,
                llm_reachable: false,
                model: 'qwen2.5:1.5b',
                base_url: 'http://127.0.0.1:11434',
                fallback_heuristic: true,
              }),
            runDueRecurring: () => of({ created: 0, rules_processed: 0 }),
          },
        },
        { provide: ThemeService, useValue: { mode: () => 'dark', toggle: () => undefined } },
      ],
    }).compileComponents();

    fixture = TestBed.createComponent(HomeComponent);
    fixture.detectChanges();
  });

  it('drops the sample figures as soon as they are cleared, before anything reloads', () => {
    const home = fixture.componentInstance;
    home.budgets.set([{ spent_amount: '28540', limit_amount: '33000' } as BudgetPublic]);
    home.savings.set([{ name: 'Emergency fund' } as SavingsPublic]);
    const ledger = TestBed.inject(LedgerService) as unknown as { sampleCleared: Subject<unknown> };

    ledger.sampleCleared.next({ tutorial_completed: true, sample_data_active: false, is_empty: true });

    expect(home.budgets()).toEqual([]);
    expect(home.savings()).toEqual([]);
    expect(home.summary()).toBeNull();
    expect(home.onboarding()?.sample_data_active).toBeFalse();
  });

  it('shows first-login tutorial instead of ledger data', () => {
    const text = (fixture.nativeElement as HTMLElement).textContent || '';
    expect(text).toContain('Welcome to USplit');
    expect(text).toContain('Tutorial');
  });
});
