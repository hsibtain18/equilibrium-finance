import { Component, OnInit, computed, inject, signal } from '@angular/core';
import { RouterLink } from '@angular/router';

import { AccountPublic } from '../../../core/api/ledger.models';
import { LedgerService } from '../../../core/api/ledger.service';
import { CurrencyService } from '../../../core/currency/currency.service';
import { SkeletonComponent } from '../../../shared/skeleton/skeleton.component';
import { EmptyStateComponent } from '../../../shared/empty-state/empty-state.component';
import { MoneyPipe } from '../../../shared/money/money.pipe';

@Component({
  selector: 'app-accounts-list',
  standalone: true,
  imports: [MoneyPipe, EmptyStateComponent, SkeletonComponent, RouterLink],
  templateUrl: './accounts-list.component.html',
  styleUrl: './accounts-list.component.scss',
})
export class AccountsListComponent implements OnInit {
  protected readonly cur = inject(CurrencyService);
  private readonly ledger = inject(LedgerService);

  readonly accounts = signal<AccountPublic[]>([]);
  readonly loading = signal(true);
  readonly error = signal<string | null>(null);

  readonly liquidAssets = computed(() =>
    this.accounts()
      .filter((a) => a.account_type !== 'credit')
      .reduce((sum, a) => sum + this.amountNumber(a.balance), 0),
  );

  readonly liabilities = computed(() =>
    this.accounts()
      .filter((a) => a.account_type === 'credit')
      .reduce((sum, a) => sum + this.amountNumber(a.balance), 0),
  );

  readonly totalLiquid = computed(() => this.liquidAssets() + this.liabilities());

  ngOnInit(): void {
    this.ledger.listAccounts().subscribe({
      next: (accounts) => {
        this.accounts.set(accounts);
        this.loading.set(false);
      },
      error: () => {
        this.error.set('Could not load accounts.');
        this.loading.set(false);
      },
    });
  }

  amountNumber(value: string | number): number {
    return typeof value === 'number' ? value : Number(value);
  }

  iconFor(type: string): string {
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

  labelFor(type: string): string {
    switch (type) {
      case 'bank':
        return 'Current account';
      case 'wallet':
        return 'Digital wallet';
      case 'credit':
        return 'Credit / liability';
      default:
        return 'Cash';
    }
  }
}
