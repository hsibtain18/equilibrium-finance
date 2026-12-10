import { CurrencyPipe } from '@angular/common';
import { Component, OnInit, inject, signal } from '@angular/core';
import { ActivatedRoute, RouterLink } from '@angular/router';

import { GroupDetailPublic } from '../../../core/api/ledger.models';
import { LedgerService } from '../../../core/api/ledger.service';

@Component({
  selector: 'app-group-detail',
  standalone: true,
  imports: [CurrencyPipe, RouterLink],
  templateUrl: './group-detail.component.html',
  styleUrl: './group-detail.component.scss',
})
export class GroupDetailComponent implements OnInit {
  private readonly route = inject(ActivatedRoute);
  private readonly ledger = inject(LedgerService);

  readonly detail = signal<GroupDetailPublic | null>(null);
  readonly settling = signal(false);
  readonly message = signal<string | null>(null);
  readonly error = signal<string | null>(null);

  ngOnInit(): void {
    const id = this.route.snapshot.paramMap.get('id');
    if (!id) {
      this.error.set('Missing group id');
      return;
    }
    this.load(id);
  }

  load(id: string): void {
    this.ledger.getGroupDetail(id).subscribe({
      next: (detail) => this.detail.set(detail),
      error: () => this.error.set('Group not found'),
    });
  }

  settle(): void {
    const current = this.detail();
    if (!current || this.settling() || current.status === 'settled') return;
    this.settling.set(true);
    this.ledger.settleGroup(current.id, `Trip settle ${current.name}`).subscribe({
      next: (detail) => {
        this.detail.set(detail);
        this.settling.set(false);
        this.message.set('Trip settled — IOUs created from balances');
      },
      error: (err) => {
        this.settling.set(false);
        this.error.set(err?.error?.detail ?? 'Settle failed');
      },
    });
  }

  amountNumber(value: string | number): number {
    return typeof value === 'number' ? value : Number(value);
  }

  initials(name: string): string {
    return (
      name
        .trim()
        .split(/\s+/)
        .slice(0, 2)
        .map((p) => p[0]?.toUpperCase() ?? '')
        .join('') || '?'
    );
  }
}
