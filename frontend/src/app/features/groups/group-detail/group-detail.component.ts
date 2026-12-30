import { DatePipe } from '@angular/common';
import { Component, OnInit, inject, signal } from '@angular/core';
import { ActivatedRoute, Router, RouterLink } from '@angular/router';
import { firstValueFrom } from 'rxjs';

import { GroupDetailPublic, GroupPool } from '../../../core/api/ledger.models';
import { LedgerService } from '../../../core/api/ledger.service';
import { SampleBannerComponent, isSampleLock } from '../../../shared/sample-banner/sample-banner.component';
import { apiErrorMessage } from '../../../core/api/api-status.service';
import { CurrencyService } from '../../../core/currency/currency.service';
import { MoneyPipe } from '../../../shared/money/money.pipe';
import { AuthService } from '../../../core/auth/auth.service';
import { ConfirmService } from '../../../shared/confirm/confirm.service';
import { ItemActionsService } from '../../../shared/manage/item-actions.service';
import { AvatarComponent } from '../../../shared/avatar/avatar.component';
import { t } from '../../../core/i18n/t';
import { TPipe } from '../../../core/i18n/t.pipe';
import { SampleLockService } from '../../../core/onboarding/sample-lock.service';

@Component({
  selector: 'app-group-detail',
  standalone: true,
  imports: [TPipe, AvatarComponent, DatePipe, MoneyPipe, RouterLink, SampleBannerComponent],
  templateUrl: './group-detail.component.html',
  styleUrl: './group-detail.component.scss',
})
export class GroupDetailComponent implements OnInit {
  private readonly sampleLock = inject(SampleLockService);
  protected readonly cur = inject(CurrencyService);
  private readonly route = inject(ActivatedRoute);
  private readonly ledger = inject(LedgerService);
  private readonly router = inject(Router);
  private readonly auth = inject(AuthService);
  private readonly confirm = inject(ConfirmService);
  private readonly actions = inject(ItemActionsService);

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
      this.error.set(t('Missing group id'));
      return;
    }
    this.load(id);
  }

  load(id: string): void {
    this.ledger.getGroupDetail(id).subscribe({
      next: (detail) => this.detail.set(detail),
      error: (err) => this.error.set(apiErrorMessage(err, t('Group not found'))),
    });
  }

  /** Only the person who made the trip can change it. */
  isOwner(group: GroupDetailPublic): boolean {
    const me = this.auth.getUserId();
    return group.members.some((m) => m.role === 'owner' && m.user_id === me);
  }

  async manage(group: GroupDetailPublic): Promise<void> {
    if (this.preview()) return void this.sampleLock.explain();
    const action = await this.actions.menu(group.name, [
      { id: 'edit', text: t('Rename') },
      { id: 'delete', text: t('Delete'), destructive: true },
    ]);
    if (action === 'edit') {
      const name = await this.confirm.askText({ header: t('Rename'), value: group.name });
      if (!name?.trim()) return;
      if (await this.actions.run(this.ledger.updateGroup(group.id, { name: name.trim() }), 'Saved.')) this.load(group.id);
    } else if (action === 'delete') {
      const sure = await this.actions.confirmDelete(
        t('Delete "{0}"?', group.name),
        t('The expenses stay in your transactions, and what people owe does not change.'),
      );
      if (sure && (await this.actions.run(this.ledger.deleteGroup(group.id), 'Deleted.'))) {
        void this.router.navigateByUrl('/groups');
      }
    }
  }

  async addMember(group: GroupDetailPublic): Promise<void> {
    if (this.preview()) return void this.sampleLock.explain();
    const inTrip = new Set(group.members.map((m) => m.person_id));
    const people = await firstValueFrom(this.ledger.listPeople()).catch(() => null);
    if (!people) {
      this.error.set(t('Could not load your friends'));
      return;
    }
    const others = people.filter((p) => !inTrip.has(p.id));
    if (!others.length) {
      this.message.set(t('Everyone you know is already in this trip. Add a friend first.'));
      return;
    }
    const id = await this.actions.menu(t('Add to this trip'), others.map((p) => ({ id: p.id, text: p.display_name })));
    if (id && (await this.actions.run(this.ledger.addGroupMembers(group.id, [id]), 'Added.'))) this.load(group.id);
  }

  settle(): void {
    const current = this.detail();
    if (this.preview()) return void this.sampleLock.explain();
    if (!current || this.settling() || current.status === 'settled') return;
    this.settling.set(true);
    this.ledger.settleGroup(current.id, t('Trip settle {0}', current.name)).subscribe({
      next: (detail) => {
        this.detail.set(detail);
        this.settling.set(false);
        this.message.set(t('Trip settled — IOUs created from balances'));
      },
      error: (err) => {
        this.settling.set(false);
        if (isSampleLock(err)) this.preview.set(true);
        this.error.set(apiErrorMessage(err, t('Settle failed')));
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
}
