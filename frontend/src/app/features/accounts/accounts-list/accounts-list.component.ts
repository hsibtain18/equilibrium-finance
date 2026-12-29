import { Component, OnInit, computed, inject, signal } from '@angular/core';
import { RouterLink } from '@angular/router';

import { AccountPublic } from '../../../core/api/ledger.models';
import { LedgerService } from '../../../core/api/ledger.service';
import { AuthService } from '../../../core/auth/auth.service';
import { CurrencyService } from '../../../core/currency/currency.service';
import { SkeletonComponent } from '../../../shared/skeleton/skeleton.component';
import { EmptyStateComponent } from '../../../shared/empty-state/empty-state.component';
import { MoneyPipe } from '../../../shared/money/money.pipe';
import { ConfirmService } from '../../../shared/confirm/confirm.service';
import { ItemActionsService } from '../../../shared/manage/item-actions.service';
import { t } from '../../../core/i18n/t';
import { TPipe } from '../../../core/i18n/t.pipe';

@Component({
  selector: 'app-accounts-list',
  standalone: true,
  imports: [TPipe, MoneyPipe, EmptyStateComponent, SkeletonComponent, RouterLink],
  templateUrl: './accounts-list.component.html',
  styleUrl: './accounts-list.component.scss',
})
export class AccountsListComponent implements OnInit {
  protected readonly auth = inject(AuthService);
  protected readonly cur = inject(CurrencyService);
  private readonly ledger = inject(LedgerService);
  private readonly actions = inject(ItemActionsService);
  private readonly confirm = inject(ConfirmService);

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
    this.load();
  }

  load(): void {
    this.ledger.listAccounts().subscribe({
      next: (accounts) => {
        this.accounts.set(accounts);
        this.loading.set(false);
      },
      error: () => {
        this.error.set(t('Could not load accounts.'));
        this.loading.set(false);
      },
    });
  }

  async manage(account: AccountPublic): Promise<void> {
    const action = await this.actions.menu(account.name, [
      { id: 'edit', text: t('Edit name or balance') },
      { id: 'type', text: t('Change type') },
      { id: 'delete', text: t('Delete account'), destructive: true },
    ]);
    if (action === 'edit') {
      const values = await this.confirm.form(t('Edit account'), [
        { name: 'name', label: t('Name'), value: account.name },
        { name: 'balance', label: t('Balance'), type: 'number', value: String(Number(account.balance)) },
      ]);
      if (!values?.['name']) return;
      const balance = values['balance'] === '' ? undefined : values['balance'];
      if (await this.actions.run(this.ledger.updateAccount(account.id, { name: values['name'], balance }), t('Account saved.'))) this.load();
    } else if (action === 'type') {
      const type = await this.actions.menu(t('Account type'), ['cash', 'bank', 'wallet', 'credit'].map((id) => ({ id, text: this.labelFor(id) })));
      if (type && (await this.actions.run(this.ledger.updateAccount(account.id, { account_type: type }), t('Account saved.')))) this.load();
    } else if (action === 'delete') {
      if (!(await this.actions.confirmDelete(t('Delete "{0}"?', account.name), t('Only an account with no transactions can be deleted.')))) return;
      if (await this.actions.run(this.ledger.deleteAccount(account.id), t('Account deleted.'))) this.load();
    }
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
        return t('Current account');
      case 'wallet':
        return t('Digital wallet');
      case 'credit':
        return 'Credit / liability';
      default:
        return t('Cash');
    }
  }
}
