import { CurrencyPipe, DatePipe } from '@angular/common';
import { Component, OnInit, inject, signal } from '@angular/core';
import { RouterLink } from '@angular/router';

import { HomeSummary } from '../../core/api/ledger.models';
import { LedgerService } from '../../core/api/ledger.service';
import { AuthService } from '../../core/auth/auth.service';
import { UserPublic } from '../../core/auth/auth.models';

@Component({
  selector: 'app-home',
  standalone: true,
  imports: [CurrencyPipe, DatePipe, RouterLink],
  templateUrl: './home.component.html',
  styleUrl: './home.component.scss',
})
export class HomeComponent implements OnInit {
  private readonly auth = inject(AuthService);
  private readonly ledger = inject(LedgerService);

  readonly user = signal<UserPublic | null>(null);
  readonly summary = signal<HomeSummary | null>(null);
  readonly loading = signal(true);
  readonly error = signal<string | null>(null);

  ngOnInit(): void {
    this.auth.loadMe().subscribe({
      next: (user) => {
        this.user.set(user);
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
      },
      error: () => {
        this.error.set('Session expired. Please sign in again.');
        this.loading.set(false);
        this.auth.logout();
      },
    });
  }

  logout(): void {
    this.auth.logout();
  }

  amountNumber(value: string | number): number {
    return typeof value === 'number' ? value : Number(value);
  }

  signedAmount(txnType: string, amount: string | number): number {
    const n = this.amountNumber(amount);
    return txnType === 'expense' ? -Math.abs(n) : Math.abs(n);
  }
}
