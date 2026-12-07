import { CurrencyPipe } from '@angular/common';
import { Component, OnInit, inject, signal } from '@angular/core';
import { RouterLink } from '@angular/router';

import { AccountPublic } from '../../../core/api/ledger.models';
import { LedgerService } from '../../../core/api/ledger.service';

@Component({
  selector: 'app-accounts-list',
  standalone: true,
  imports: [CurrencyPipe, RouterLink],
  templateUrl: './accounts-list.component.html',
  styleUrl: './accounts-list.component.scss',
})
export class AccountsListComponent implements OnInit {
  private readonly ledger = inject(LedgerService);

  readonly accounts = signal<AccountPublic[]>([]);
  readonly loading = signal(true);
  readonly error = signal<string | null>(null);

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
}
