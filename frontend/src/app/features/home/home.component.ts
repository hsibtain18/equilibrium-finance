import { CurrencyPipe, DatePipe, DecimalPipe } from '@angular/common';
import { Component, OnInit, computed, inject, signal } from '@angular/core';
import { RouterLink } from '@angular/router';

import { BudgetPublic, HomeSummary, SavingsPublic } from '../../core/api/ledger.models';
import { LedgerService } from '../../core/api/ledger.service';
import { AuthService } from '../../core/auth/auth.service';
import { UserPublic } from '../../core/auth/auth.models';
import { ThemeService } from '../../core/theme/theme.service';

@Component({
  selector: 'app-home',
  standalone: true,
  imports: [CurrencyPipe, DatePipe, DecimalPipe, RouterLink],
  templateUrl: './home.component.html',
  styleUrl: './home.component.scss',
})
export class HomeComponent implements OnInit {
  private readonly auth = inject(AuthService);
  private readonly ledger = inject(LedgerService);
  readonly theme = inject(ThemeService);

  readonly user = signal<UserPublic | null>(null);
  readonly summary = signal<HomeSummary | null>(null);
  readonly budgets = signal<BudgetPublic[]>([]);
  readonly savings = signal<SavingsPublic[]>([]);
  readonly loading = signal(true);
  readonly error = signal<string | null>(null);
  readonly hideBalances = signal(false);

  readonly greeting = computed(() => {
    const hour = new Date().getHours();
    if (hour < 12) return 'Good morning';
    if (hour < 17) return 'Good afternoon';
    return 'Good evening';
  });

  readonly firstName = computed(() => {
    const name = this.user()?.full_name?.trim() || this.user()?.email || 'there';
    return name.split(/\s+/)[0];
  });

  readonly dateLine = computed(() => {
    const d = new Date();
    return d.toLocaleDateString('en-PK', {
      weekday: 'long',
      day: 'numeric',
      month: 'short',
    });
  });

  readonly budgetRollup = computed(() => {
    const rows = this.budgets();
    if (!rows.length) return null;
    const spent = rows.reduce((sum, b) => sum + this.amountNumber(b.spent_amount), 0);
    const limit = rows.reduce((sum, b) => sum + this.amountNumber(b.limit_amount), 0);
    const left = Math.max(limit - spent, 0);
    const pct = limit ? Math.min((spent / limit) * 100, 100) : 0;
    return { spent, limit, left, pct };
  });

  readonly topGoal = computed(() => this.savings()[0] ?? null);

  ngOnInit(): void {
    this.auth.loadMe().subscribe({
      next: (user) => {
        this.user.set(user);
        this.ledger.getSettings().subscribe({
          next: (s) => this.hideBalances.set(s.hide_balances),
          error: () => undefined,
        });
        this.ledger.getHomeSummary().subscribe({
          next: (summary) => {
            this.summary.set(summary);
            this.loading.set(false);
          },
          error: () => {
            this.error.set('Could not load ledger summary.');
            this.loading.set(false);
          },
        });
        this.ledger.listBudgets().subscribe({ next: (b) => this.budgets.set(b) });
        this.ledger.listSavings().subscribe({ next: (s) => this.savings.set(s) });
      },
      error: () => {
        this.error.set('Session expired. Please sign in again.');
        this.loading.set(false);
        this.auth.logout();
      },
    });
  }

  toggleHide(): void {
    const next = !this.hideBalances();
    this.hideBalances.set(next);
    this.ledger.updateSettings({ hide_balances: next }).subscribe({
      error: () => undefined,
    });
  }

  amountNumber(value: string | number): number {
    return typeof value === 'number' ? value : Number(value);
  }

  signedAmount(txnType: string, amount: string | number): number {
    const n = this.amountNumber(amount);
    return txnType === 'income' ? Math.abs(n) : -Math.abs(n);
  }

  masked(amount: string | number, currency = 'PKR'): string {
    if (this.hideBalances()) return '••••••';
    return new Intl.NumberFormat('en-PK', {
      style: 'currency',
      currency,
      currencyDisplay: 'narrowSymbol',
      maximumFractionDigits: 0,
    }).format(this.amountNumber(amount));
  }

  accountIcon(type: string): string {
    switch (type) {
      case 'bank':
        return 'account_balance';
      case 'wallet':
        return 'account_balance_wallet';
      case 'credit':
        return 'credit_card';
      default:
        return 'payments';
    }
  }

  txnIcon(txnType: string, category?: string | null): string {
    if (txnType === 'income') return 'south_west';
    if (txnType === 'transfer') return 'swap_horiz';
    const c = (category || '').toLowerCase();
    if (c.includes('food')) return 'restaurant';
    if (c.includes('transport')) return 'directions_bus';
    if (c.includes('bill')) return 'bolt';
    if (c.includes('shop')) return 'shopping_bag';
    return 'receipt_long';
  }
}
