import { Component, OnInit, computed, inject, signal, WritableSignal } from '@angular/core';
import { FormBuilder, ReactiveFormsModule, Validators } from '@angular/forms';
import { RouterLink } from '@angular/router';

import { FriendRecordedDebt, IouPublic, PersonPublic } from '../../core/api/ledger.models';
import { LedgerService } from '../../core/api/ledger.service';
import { SampleBannerComponent, isSampleLock } from '../../shared/sample-banner/sample-banner.component';
import { apiErrorMessage } from '../../core/api/api-status.service';
import { ConfirmService } from '../../shared/confirm/confirm.service';
import { CurrencyService } from '../../core/currency/currency.service';
import { EmptyStateComponent } from '../../shared/empty-state/empty-state.component';
import { MoneyPipe } from '../../shared/money/money.pipe';
import { MoneyInputDirective } from '../../shared/money/money-input.directive';
import { AvatarComponent } from '../../shared/avatar/avatar.component';
import { t } from '../../core/i18n/t';
import { TPipe } from '../../core/i18n/t.pipe';
import { SampleLockService } from '../../core/onboarding/sample-lock.service';

@Component({
  selector: 'app-friends',
  standalone: true,
  imports: [TPipe, AvatarComponent, MoneyInputDirective, MoneyPipe, EmptyStateComponent, ReactiveFormsModule, RouterLink, SampleBannerComponent],
  templateUrl: './friends.component.html',
  styleUrl: './friends.component.scss',
})
export class FriendsComponent implements OnInit {
  private readonly sampleLock = inject(SampleLockService);
  protected readonly cur = inject(CurrencyService);
  private readonly fb = inject(FormBuilder);
  private readonly ledger = inject(LedgerService);
  private readonly confirm = inject(ConfirmService);

  readonly people = signal<PersonPublic[]>([]);
  readonly ious = signal<IouPublic[]>([]);
  readonly friendDebts = signal<FriendRecordedDebt[]>([]);
  readonly shownFriendDebts = computed(() => (['all', 'i_owe'].includes(this.filter()) ? this.friendDebts() : []));
  readonly error = signal<string | null>(null);
  readonly message = signal<string | null>(null);
  readonly pendingRequests = signal(0);
  readonly filter = signal<'all' | 'they_owe' | 'i_owe' | 'settled'>('all');
  readonly showPersonForm = signal(false);
  readonly showIouForm = signal(false);
  readonly preview = signal(false);

  readonly filteredIous = computed(() => {
    const f = this.filter();
    return this.ious().filter((i) => {
      if (f === 'all') return true;
      if (f === 'settled') return i.status !== 'open';
      return i.direction === f && i.status === 'open';
    });
  });

  readonly settledCount = computed(() => this.ious().filter((i) => i.status !== 'open').length);

  readonly owedToYou = computed(() =>
    this.ious()
      .filter((i) => i.direction === 'they_owe' && i.status === 'open')
      .reduce((sum, i) => sum + Number(i.remaining_amount), 0),
  );

  readonly youOwe = computed(
    () =>
      this.ious()
        .filter((i) => i.direction === 'i_owe' && i.status === 'open')
        .reduce((sum, i) => sum + Number(i.remaining_amount), 0) +
      this.friendDebts().reduce((sum, d) => sum + Number(d.amount), 0),
  );

  readonly net = computed(() => this.owedToYou() - this.youOwe());
  readonly theyOweCount = computed(
    () => this.ious().filter((i) => i.direction === 'they_owe' && i.status === 'open').length,
  );
  readonly iOweCount = computed(
    () => this.ious().filter((i) => i.direction === 'i_owe' && i.status === 'open').length + this.friendDebts().length,
  );

  readonly personForm = this.fb.nonNullable.group({
    display_name: ['', Validators.required],
    email: [''],
    phone: [''],
    invite: [false],
  });

  readonly iouForm = this.fb.nonNullable.group({
    person_id: ['', Validators.required],
    direction: ['they_owe' as 'they_owe' | 'i_owe', Validators.required],
    amount: [null as number | null, [Validators.required, Validators.min(0.01)]],
    note: [''],
  });

  ngOnInit(): void {
    this.ledger.getOnboardingStatus().subscribe({
      next: (ob) => this.preview.set(ob.sample_data_active),
    });
    this.reload();
  }

  reload(): void {
    this.ledger.listPeople().subscribe((p) => {
      this.people.set(p);
      if (p.length && !this.iouForm.value.person_id) {
        this.iouForm.patchValue({ person_id: p[0].id });
      }
    });
    this.ledger.listIous().subscribe((i) => this.ious.set(i));
    this.ledger.listFriendRecordedDebts().subscribe((d) => this.friendDebts.set(d));
    this.ledger.listFriendRequests().subscribe({
      next: (r) => this.pendingRequests.set(r.incoming.length),
      error: () => this.pendingRequests.set(0),
    });
  }

  addPerson(): void {
    if (this.preview()) return void this.sampleLock.explain();
    if (this.personForm.invalid) {
      this.personForm.markAllAsTouched();
      return;
    }
    const v = this.personForm.getRawValue();
    this.ledger
      .createPerson({
        display_name: v.display_name.trim(),
        email: v.email || null,
        phone: v.phone || null,
        invite: v.invite,
      })
      .subscribe({
        next: () => {
          this.personForm.reset({ display_name: '', email: '', phone: '', invite: false });
          this.message.set(t('Person saved'));
          this.showPersonForm.set(false);
          this.reload();
        },
        error: (err) => this.fail(err, t('Could not add person')),
      });
  }

  addIou(): void {
    if (this.preview()) return void this.sampleLock.explain();
    if (this.iouForm.invalid) {
      this.iouForm.markAllAsTouched();
      return;
    }
    const v = this.iouForm.getRawValue();
    this.ledger
      .createIou({
        person_id: v.person_id,
        direction: v.direction,
        amount: v.amount ?? 0,
        note: v.note || null,
      })
      .subscribe({
        next: () => {
          this.message.set(t('IOU recorded'));
          this.showIouForm.set(false);
          this.reload();
        },
        error: (err) => this.fail(err, t('Could not create IOU')),
      });
  }

  async settle(iou: IouPublic): Promise<void> {
    if (this.preview()) return void this.sampleLock.explain();
    const raw = await this.confirm.askText({
      header: t('Settle up'),
      message: t('Remaining: {0}', this.cur.format(iou.remaining_amount)),
      value: String(iou.remaining_amount),
      type: 'number',
      confirmText: t('Settle'),
    });
    if (!raw || Number(raw) <= 0) return;
    this.ledger.settleIou(iou.id, raw).subscribe({
      next: () => this.reload(),
      error: (err) => this.fail(err, t('Settle failed')),
    });
  }

  private fail(err: { status?: number; error?: { detail?: string } }, fallback: string): void {
    if (isSampleLock(err)) this.preview.set(true);
    this.error.set(apiErrorMessage(err, fallback));
  }

  invite(person: PersonPublic): void {
    this.ledger.invitePerson(person.id).subscribe({
      next: (inv) => {
        this.error.set(null);
        this.message.set(this.inviteMessage(person.display_name, inv.status));
        this.reload();
      },
      error: (err) => this.error.set(apiErrorMessage(err, t('Invite failed'))),
    });
  }

  private inviteMessage(name: string, status: string): string {
    switch (status) {
      case 'sent':
        return t('Invitation emailed to {0}', name);
      case 'failed':
        return t('Email to {0} could not be delivered. Try again later.', name);
      case 'not_configured':
        return t("Email delivery isn't set up on this server, so {0} wasn't emailed.", name);
      default:
        return t('Invite saved for {0}', name);
    }
  }

  focusIou(): void {
    if (this.preview()) return void this.sampleLock.explain();
    this.showIouForm.set(true);
    setTimeout(() => document.getElementById('iou-form')?.scrollIntoView({ block: 'nearest' }));
  }

  /** Opens or closes a form. On sample data it says why nothing can be added, before anything is typed. */
  toggleForm(form: WritableSignal<boolean>): void {
    if (!form() && this.preview()) return void this.sampleLock.explain();
    form.update((open) => !open);
  }
}
