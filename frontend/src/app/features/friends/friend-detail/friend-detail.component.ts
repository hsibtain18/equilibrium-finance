import { DatePipe, formatDate } from '@angular/common';
import { Component, LOCALE_ID, OnInit, computed, inject, signal } from '@angular/core';
import { ActivatedRoute, Router, RouterLink } from '@angular/router';
import { firstValueFrom } from 'rxjs';

import { apiErrorMessage } from '../../../core/api/api-status.service';
import { HistoryEvent, PersonHistory, ReminderPreview } from '../../../core/api/ledger.models';
import { LedgerService } from '../../../core/api/ledger.service';
import { ConfirmService } from '../../../shared/confirm/confirm.service';
import { SampleBannerComponent, isSampleLock } from '../../../shared/sample-banner/sample-banner.component';
import { CurrencyService } from '../../../core/currency/currency.service';
import { SkeletonComponent } from '../../../shared/skeleton/skeleton.component';
import { MoneyPipe } from '../../../shared/money/money.pipe';
import { ItemActionsService } from '../../../shared/manage/item-actions.service';

type Filter = 'all' | 'bills' | 'payments';
import { AvatarComponent } from '../../../shared/avatar/avatar.component';
import { isRtl, t } from '../../../core/i18n/t';
import { fromServer } from '../../../core/i18n/server-text';
import { AuthService } from '../../../core/auth/auth.service';
import { ShareCard, shareCard } from '../../../shared/share-card/share-card';
import { FromServerPipe, TPipe } from '../../../core/i18n/t.pipe';
import { SampleLockService } from '../../../core/onboarding/sample-lock.service';
import { PlanService } from '../../../core/plan/plan.service';
import { PlanHintComponent } from '../../../shared/plan-hint/plan-hint.component';

@Component({
  selector: 'app-friend-detail',
  standalone: true,
  imports: [TPipe, FromServerPipe, AvatarComponent, MoneyPipe, SkeletonComponent, DatePipe, RouterLink, SampleBannerComponent, PlanHintComponent],
  templateUrl: './friend-detail.component.html',
  styleUrl: './friend-detail.component.scss',
})
export class FriendDetailComponent implements OnInit {
  private readonly sampleLock = inject(SampleLockService);
  protected readonly cur = inject(CurrencyService);
  private readonly route = inject(ActivatedRoute);
  private readonly ledger = inject(LedgerService);
  private readonly confirm = inject(ConfirmService);
  private readonly plan = inject(PlanService);
  private readonly router = inject(Router);
  private readonly actions = inject(ItemActionsService);
  private readonly auth = inject(AuthService);
  private readonly locale = inject(LOCALE_ID);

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
    this.plan.load();
    this.load();
  }

  load(): void {
    if (!this.id) {
      this.state.set('error');
      this.error.set(t('Friend not found'));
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
        this.error.set(apiErrorMessage(err, t('Could not load this friend.')));
      },
    });
  }

  async manage(): Promise<void> {
    const person = this.history()?.person;
    if (this.preview()) return void this.sampleLock.explain();
    if (!person) return;
    const action = await this.actions.menu(person.display_name, [
      { id: 'edit', text: t('Edit details') },
      { id: 'delete', text: t('Delete friend'), destructive: true },
    ]);
    if (action === 'edit') {
      const fields = [
        { name: 'display_name', label: t('Name'), value: person.display_name },
        { name: 'phone', label: t('Phone'), type: 'tel' as const, value: person.phone ?? '' },
      ];
      // Someone on the app owns their email address.
      if (!person.linked_user_id) fields.push({ name: 'email', label: t('Email'), value: person.email ?? '' });
      const values = await this.confirm.form(t('Edit friend'), fields);
      if (!values?.['display_name']) return;
      if (await this.actions.run(this.ledger.updatePerson(person.id, values), 'Saved.')) this.load();
    } else if (action === 'delete') {
      const sure = await this.actions.confirmDelete(
        t('Delete {0}?', person.display_name),
        t('They leave your friends list. Past expenses and trips keep their name.'),
      );
      if (sure && (await this.actions.run(this.ledger.deletePerson(person.id), t('Friend deleted.')))) {
        void this.router.navigateByUrl('/friends');
      }
    }
  }

  /** IOUs you wrote down yourself. Ones from shared expenses follow the expense. */
  async manageIou(event: HistoryEvent): Promise<void> {
    const id = event.iou_id;
    if (this.preview()) return void this.sampleLock.explain();
    if (!id) return;
    const action = await this.actions.menu(event.title, [
      { id: 'edit', text: t('Edit amount or note') },
      { id: 'delete', text: t('Delete IOU'), destructive: true },
    ]);
    if (action === 'edit') {
      const values = await this.confirm.form(t('Edit IOU'), [
        { name: 'amount', label: t('Amount'), type: 'number', value: String(Number(event.amount)) },
        { name: 'note', label: t('Note'), value: event.title === 'IOU' ? '' : event.title },
      ]);
      if (!values || Number(values['amount']) <= 0) return;
      if (await this.actions.run(this.ledger.updateIou(id, values), t('IOU saved.'))) this.load();
    } else if (action === 'delete') {
      const sure = await this.actions.confirmDelete(t('Delete this IOU?'), t('It and its recorded payments are removed.'));
      if (sure && (await this.actions.run(this.ledger.deleteIou(id), t('IOU deleted.')))) this.load();
    }
  }

  async settle(direction: 'they_owe' | 'i_owe'): Promise<void> {
    if (this.preview()) return void this.sampleLock.explain();
    if (this.busy()) return;
    const open = direction === 'they_owe' ? this.theyOwe() : this.iOwe();
    if (open <= 0) return;
    const name = this.history()?.person.display_name ?? 'them';
    const raw = await this.confirm.askText({
      header: direction === 'they_owe' ? t('Got money from {0}?', name) : t('Pay {0}', name),
      message: t('Open: {0}. The oldest bills are cleared first.', this.cur.format(open)),
      value: String(open),
      type: 'number',
      confirmText: direction === 'they_owe' ? t('Record payment') : t('Pay'),
    });
    const amount = Number(raw);
    if (!raw || !Number.isFinite(amount) || amount <= 0) return;
    this.busy.set(true);
    this.error.set(null);
    this.ledger.settleWithPerson(this.id, amount, direction).subscribe({
      next: (h) => {
        this.busy.set(false);
        this.history.set(h);
        this.message.set(t('Recorded {0} with {1}.', this.cur.format(amount), name));
      },
      error: (err) => {
        this.busy.set(false);
        if (isSampleLock(err)) this.preview.set(true);
        this.error.set(apiErrorMessage(err, t('Could not record that payment.')));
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
      this.error.set(apiErrorMessage(err, t('Could not build the reminder.')));
      return null;
    } finally {
      this.reminding.set(false);
    }
  }

  /** A picture shows in the chat; only text can be addressed straight to their number. */
  async sendOnWhatsApp(): Promise<void> {
    const way = await this.actions.menu(t('Send on WhatsApp'), [
      { id: 'picture', text: t('As a picture') },
      { id: 'text', text: t('As text, straight to their chat') },
    ]);
    if (way === 'picture') await this.sharePicture();
    else if (way === 'text') await this.openWhatsApp();
  }

  /** The bills they still owe, oldest first, as a picture to send. */
  pictureCard(): ShareCard {
    const friend = this.history()?.person.display_name ?? t('Friend');
    const me = this.auth.currentUser()?.full_name || t('Me');
    const open = (this.history()?.events ?? [])
      .filter((e) => e.kind !== 'settlement' && e.direction === 'they_owe' && e.status === 'open' && this.num(e.remaining) > 0)
      .sort((a, b) => a.at.localeCompare(b.at));
    return {
      title: t('Open between {0} and {1}', me, friend),
      subtitle: formatDate(new Date(), 'd MMM y', this.locale),
      amountLabel: t('{0} owes {1}', friend, me),
      amount: this.cur.format(this.theyOwe()),
      rows: open.map((e) => ({
        label: t(fromServer(e.title, true) ?? e.title),
        sub: formatDate(e.at, 'd MMM y', this.locale),
        value: this.cur.format(this.num(e.remaining)),
      })),
      footer: t('Please settle when you can. Thanks, {0}.', me),
      more: (count) => t('and {0} more', count),
      rtl: isRtl(),
    };
  }

  async sharePicture(): Promise<void> {
    try {
      await shareCard(this.pictureCard(), 'usplit-reminder.png');
    } catch {
      this.error.set(t('Could not make the picture.'));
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
    if (this.preview()) return void this.sampleLock.explain();
    if (this.busy() || this.reminding()) return;
    if (this.plan.full('reminders') && !(await this.plan.allows('reminders'))) return;
    const name = this.history()?.person.display_name ?? 'them';
    const ok = await this.confirm.ask({
      header: t('Remind {0}?', name),
      message: t('{0} gets the numbered list in their notifications and by email. You can send one reminder every 24 hours.', name),
      confirmText: t('Send reminder'),
    });
    if (!ok) return;
    this.reminding.set(true);
    this.error.set(null);
    try {
      const sent = await firstValueFrom(this.ledger.remindPerson(this.id));
      this.plan.load();
      this.message.set(t('Reminder sent to {0}: {1} across {2} {3}.', name, this.cur.format(Number(sent.total)), sent.count, sent.count === 1 ? 'bill' : 'bills'));
    } catch (err) {
      this.error.set(apiErrorMessage(err, t('Could not send the reminder.')));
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

  num(value: string | number | null | undefined): number {
    return Number(value ?? 0);
  }
}
