import { DatePipe } from '@angular/common';
import { Component, OnInit, computed, inject, signal } from '@angular/core';
import { ActivatedRoute, RouterLink } from '@angular/router';
import { firstValueFrom } from 'rxjs';

import { apiErrorMessage } from '../../../core/api/api-status.service';
import { HistoryEvent, PersonHistory, ReminderPreview } from '../../../core/api/ledger.models';
import { LedgerService } from '../../../core/api/ledger.service';
import { ConfirmService } from '../../../shared/confirm/confirm.service';
import { SampleBannerComponent, isSampleLock } from '../../../shared/sample-banner/sample-banner.component';
import { CurrencyService } from '../../../core/currency/currency.service';
import { SkeletonComponent } from '../../../shared/skeleton/skeleton.component';
import { MoneyPipe } from '../../../shared/money/money.pipe';

type Filter = 'all' | 'bills' | 'payments';

@Component({
  selector: 'app-friend-detail',
  standalone: true,
  imports: [MoneyPipe, SkeletonComponent, DatePipe, RouterLink, SampleBannerComponent],
  templateUrl: './friend-detail.component.html',
  styleUrl: './friend-detail.component.scss',
})
export class FriendDetailComponent implements OnInit {
  protected readonly cur = inject(CurrencyService);
  private readonly route = inject(ActivatedRoute);
  private readonly ledger = inject(LedgerService);
  private readonly confirm = inject(ConfirmService);

  readonly history = signal<PersonHistory | null>(null);
  readonly state = signal<'loading' | 'ready' | 'error'>('loading');
  readonly error = signal<string | null>(null);
  readonly message = signal<string | null>(null);
  readonly busy = signal(false);
  readonly preview = signal(false);
  readonly filter = signal<Filter>('all');
  /** The reminder text shown under the reminder card (Preview or WhatsApp). */
  readonly reminder = signal<ReminderPreview | null>(null);
  readonly reminding = signal(false);

  readonly theyOwe = computed(() => Number(this.history()?.they_owe ?? 0));
  readonly iOwe = computed(() => Number(this.history()?.i_owe ?? 0));
  readonly theyRecorded = computed(() => Number(this.history()?.they_recorded ?? 0));
  /** What they recorded beyond your own entries, so a debt you both wrote down counts once. */
  readonly extraOwed = computed(() => Math.max(this.theyRecorded() - this.iOwe(), 0));
  readonly net = computed(() => Number(this.history()?.net ?? 0) - this.extraOwed());

  readonly events = computed(() => {
    const all = this.history()?.events ?? [];
    switch (this.filter()) {
      case 'bills':
        return all.filter((e) => e.kind !== 'settlement');
      case 'payments':
        return all.filter((e) => e.kind === 'settlement');
      default:
        return all;
    }
  });

  private id = '';

  ngOnInit(): void {
    this.id = this.route.snapshot.paramMap.get('id') ?? '';
    this.ledger.getOnboardingStatus().subscribe({ next: (ob) => this.preview.set(ob.sample_data_active) });
    this.load();
  }

  load(): void {
    if (!this.id) {
      this.state.set('error');
      this.error.set('Friend not found');
      return;
    }
    this.state.set('loading');
    this.ledger.getPersonHistory(this.id).subscribe({
      next: (h) => {
        this.history.set(h);
        this.state.set('ready');
      },
      error: (err) => {
        this.state.set('error');
        this.error.set(apiErrorMessage(err, 'Could not load this friend.'));
      },
    });
  }

  async settle(direction: 'they_owe' | 'i_owe'): Promise<void> {
    if (this.preview() || this.busy()) return;
    const open = direction === 'they_owe' ? this.theyOwe() : this.iOwe();
    if (open <= 0) return;
    const name = this.history()?.person.display_name ?? 'them';
    const raw = await this.confirm.askText({
      header: direction === 'they_owe' ? `Got money from ${name}?` : `Pay ${name}`,
      message: `Open: ${this.cur.format(open)}. The oldest bills are cleared first.`,
      value: String(open),
      type: 'number',
      confirmText: direction === 'they_owe' ? 'Record payment' : 'Pay',
    });
    const amount = Number(raw);
    if (!raw || !Number.isFinite(amount) || amount <= 0) return;
    this.busy.set(true);
    this.error.set(null);
    this.ledger.settleWithPerson(this.id, amount, direction).subscribe({
      next: (h) => {
        this.busy.set(false);
        this.history.set(h);
        this.message.set(`Recorded ${this.cur.format(amount)} with ${name}.`);
      },
      error: (err) => {
        this.busy.set(false);
        if (isSampleLock(err)) this.preview.set(true);
        this.error.set(apiErrorMessage(err, 'Could not record that payment.'));
      },
    });
  }

  /** Loads the open bills as a numbered list and WhatsApp text, without sending anything. */
  async showReminder(): Promise<ReminderPreview | null> {
    this.error.set(null);
    this.reminding.set(true);
    try {
      const r = await firstValueFrom(this.ledger.getReminder(this.id));
      this.reminder.set(r);
      return r;
    } catch (err) {
      this.error.set(apiErrorMessage(err, 'Could not build the reminder.'));
      return null;
    } finally {
      this.reminding.set(false);
    }
  }

  /** Opens WhatsApp with the message filled in. The user taps send. */
  async openWhatsApp(): Promise<void> {
    const r = this.reminder() ?? (await this.showReminder());
    if (!r) return;
    const digits = (this.history()?.person.phone ?? '').replace(/\D/g, '');
    const base = digits ? `https://wa.me/${digits}` : 'https://wa.me/';
    window.open(`${base}?text=${encodeURIComponent(r.text)}`, '_blank', 'noopener');
  }

  /** Sends the reminder inside the app and by email. Friends on the app only. */
  async remindInApp(): Promise<void> {
    if (this.preview() || this.busy() || this.reminding()) return;
    const name = this.history()?.person.display_name ?? 'them';
    const ok = await this.confirm.ask({
      header: `Remind ${name}?`,
      message: `${name} gets the numbered list in their notifications and by email. You can send one reminder every 24 hours.`,
      confirmText: 'Send reminder',
    });
    if (!ok) return;
    this.reminding.set(true);
    this.error.set(null);
    try {
      const sent = await firstValueFrom(this.ledger.remindPerson(this.id));
      this.message.set(`Reminder sent to ${name}: ${this.cur.format(Number(sent.total))} across ${sent.count} ${sent.count === 1 ? 'bill' : 'bills'}.`);
    } catch (err) {
      this.error.set(apiErrorMessage(err, 'Could not send the reminder.'));
    } finally {
      this.reminding.set(false);
    }
  }

  icon(e: HistoryEvent): string {
    switch (e.kind) {
      case 'settlement':
        return 'payments';
      case 'shared_by_them':
        return 'call_received';
      case 'split':
        return 'call_split';
      default:
        return 'handshake';
    }
  }

  /** Positive when the friend owes you, negative when you owe them, 0 for informational rows. */
  sign(e: HistoryEvent): 1 | -1 {
    const theyOwe = e.direction === 'they_owe';
    return e.kind === 'settlement' ? (theyOwe ? 1 : -1) : theyOwe ? 1 : -1;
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

  num(value: string | number | null | undefined): number {
    return Number(value ?? 0);
  }
}
