import { ComponentFixture, TestBed } from '@angular/core/testing';
import { provideRouter } from '@angular/router';
import { of } from 'rxjs';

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
          },
        },
        {
          provide: LedgerService,
          useValue: {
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
            listBudgets: () => of([]),
            listSavings: () => of([]),
          },
        },
        { provide: ThemeService, useValue: { mode: () => 'dark', toggle: () => undefined } },
      ],
    }).compileComponents();

    fixture = TestBed.createComponent(HomeComponent);
    fixture.detectChanges();
  });

  it('renders spendable amount after load', () => {
    const text = (fixture.nativeElement as HTMLElement).textContent || '';
    expect(text).toContain('Good');
    expect(text).toContain('Demo');
    expect(text).toContain('Spendable');
  });
});
