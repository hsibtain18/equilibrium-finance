import { CurrencyPipe } from '@angular/common';
import { Component, OnInit, inject, signal } from '@angular/core';
import { ActivatedRoute, RouterLink } from '@angular/router';

import { GroupDetailPublic, GroupPool } from '../../../core/api/ledger.models';
import { LedgerService } from '../../../core/api/ledger.service';
import { SampleBannerComponent, isSampleLock } from '../../../shared/sample-banner/sample-banner.component';
import { apiErrorMessage } from '../../../core/api/api-status.service';
import { CurrencyService } from '../../../core/currency/currency.service';

@Component({
  selector: 'app-group-detail',
  standalone: true,
  imports: [CurrencyPipe, RouterLink, SampleBannerComponent],
  templateUrl: './group-detail.component.html',
  styleUrl: './group-detail.component.scss',
})
export class GroupDetailComponent implements OnInit {
  protected readonly cur = inject(CurrencyService);
  private readonly route = inject(ActivatedRoute);
  private readonly ledger = inject(LedgerService);

  readonly detail = signal<GroupDetailPublic | null>(null);
  readonly settling = signal(false);
  readonly message = signal<string | null>(null);
  readonly error = signal<string | null>(null);
  readonly preview = signal(false);

  ngOnInit(): void {
    this.ledger.getOnboardingStatus().subscribe({
      next: (ob) => this.preview.set(ob.sample_data_active),
    });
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
    if (!current || this.settling() || this.preview() || current.status === 'settled') return;
    this.settling.set(true);
    this.ledger.settleGroup(current.id, `Trip settle ${current.name}`).subscribe({
      next: (detail) => {
        this.detail.set(detail);
        this.settling.set(false);
        this.message.set('Trip settled — IOUs created from balances');
      },
      error: (err) => {
        this.settling.set(false);
        if (isSampleLock(err)) this.preview.set(true);
        this.error.set(apiErrorMessage(err, 'Settle failed'));
      },
    });
  }

  readonly Math = Math;

  amountNumber(value: string | number): number {
    return typeof value === 'number' ? value : Number(value);
  }

  /** What you paid minus your share: positive means the group owes you. */
  poolNet(pool: GroupPool): number {
    return Math.round(this.amountNumber(pool.you_paid) - this.amountNumber(pool.your_share));
  }

  sharePct(share: string | number, total: string | number): number {
    const t = this.amountNumber(total);
    return t > 0 ? Math.min(100, (this.amountNumber(share) / t) * 100) : 0;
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
