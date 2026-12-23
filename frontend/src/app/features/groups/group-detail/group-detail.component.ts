import { Component, OnInit, inject, signal } from '@angular/core';
import { ActivatedRoute, RouterLink } from '@angular/router';

import { GroupDetailPublic, GroupPool } from '../../../core/api/ledger.models';
import { LedgerService } from '../../../core/api/ledger.service';
import { SampleBannerComponent, isSampleLock } from '../../../shared/sample-banner/sample-banner.component';
import { apiErrorMessage } from '../../../core/api/api-status.service';
import { CurrencyService } from '../../../core/currency/currency.service';
import { MoneyPipe } from '../../../shared/money/money.pipe';

@Component({
  selector: 'app-group-detail',
  standalone: true,
  imports: [MoneyPipe, RouterLink, SampleBannerComponent],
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
      error: (err) => this.error.set(apiErrorMessage(err, 'Group not found')),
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
  /**
   * The fewest payments that settle the trip: the person who owes most pays the person
   * who is owed most, until everyone is level.
   */
  payments(balances: { display_name: string; net_amount: string | number }[]): { from: string; to: string; amount: number }[] {
    const debtors = balances
      .map((b) => ({ name: b.display_name, left: -this.amountNumber(b.net_amount) }))
      .filter((b) => b.left > 0.5)
      .sort((a, b) => b.left - a.left);
    const creditors = balances
      .map((b) => ({ name: b.display_name, left: this.amountNumber(b.net_amount) }))
      .filter((b) => b.left > 0.5)
      .sort((a, b) => b.left - a.left);
    const out: { from: string; to: string; amount: number }[] = [];
    let i = 0;
    let j = 0;
    while (i < debtors.length && j < creditors.length) {
      const pay = Math.min(debtors[i].left, creditors[j].left);
      out.push({ from: debtors[i].name, to: creditors[j].name, amount: Math.round(pay) });
      debtors[i].left -= pay;
      creditors[j].left -= pay;
      if (debtors[i].left < 0.5) i++;
      if (creditors[j].left < 0.5) j++;
    }
    return out.filter((p) => p.amount > 0);
  }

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
