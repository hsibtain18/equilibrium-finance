import { VerifyBannerComponent } from '../../../shared/verify-banner/verify-banner.component';
import { Component, OnInit, computed, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { ActivatedRoute, Router, RouterLink } from '@angular/router';

import {
  FriendRequestPublic,
  FriendRequestResult,
  FriendSearchResult,
} from '../../../core/api/ledger.models';
import { AvatarComponent } from '../../../shared/avatar/avatar.component';
import { LedgerService } from '../../../core/api/ledger.service';
import { apiErrorMessage } from '../../../core/api/api-status.service';
import { t } from '../../../core/i18n/t';
import { FromServerPipe, TPipe } from '../../../core/i18n/t.pipe';

const EMAIL_RE = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;

@Component({
  selector: 'app-add-friend',
  standalone: true,
  imports: [TPipe, FromServerPipe, VerifyBannerComponent, AvatarComponent, FormsModule, RouterLink],
  templateUrl: './add-friend.component.html',
  styleUrl: './add-friend.component.scss',
})
export class AddFriendComponent implements OnInit {
  private readonly ledger = inject(LedgerService);
  private readonly route = inject(ActivatedRoute);
  private readonly router = inject(Router);

  email = '';
  inviteName = '';

  readonly searching = signal(false);
  readonly sending = signal(false);
  readonly result = signal<FriendSearchResult | null>(null);
  readonly error = signal<string | null>(null);
  readonly notice = signal<FriendRequestResult | null>(null);
  readonly incoming = signal<FriendRequestPublic[]>([]);
  readonly outgoing = signal<FriendRequestPublic[]>([]);
  readonly busyId = signal<string | null>(null);
  readonly copied = signal(false);

  readonly emailValid = computed(() => EMAIL_RE.test(this.emailValue()));
  private readonly emailValue = signal('');

  ngOnInit(): void {
    this.loadRequests();
    const preset = this.route.snapshot.queryParamMap.get('email');
    if (preset) {
      this.setEmail(preset);
      this.search();
    }
  }

  setEmail(value: string): void {
    this.email = value;
    this.emailValue.set(value.trim());
    this.result.set(null);
    this.notice.set(null);
    this.error.set(null);
  }

  loadRequests(): void {
    this.ledger.listFriendRequests().subscribe({
      next: (res) => {
        this.incoming.set(res.incoming);
        this.outgoing.set(res.outgoing);
      },
      error: () => undefined,
    });
  }

  /** Enter an email and send. A person already on USplit gets a request; anyone else gets an invite. */
  sendEmail(): void {
    const email = this.email.trim();
    if (!EMAIL_RE.test(email) || this.searching() || this.sending()) return;
    this.searching.set(true);
    this.error.set(null);
    this.notice.set(null);
    this.ledger.searchFriendByEmail(email).subscribe({
      next: (res) => {
        this.searching.set(false);
        this.result.set(res);
        if (res.relationship === 'none') this.send();
      },
      error: (err) => {
        this.searching.set(false);
        this.result.set(null);
        this.error.set(apiErrorMessage(err, t('Could not send. Try again.')));
      },
    });
  }

  search(): void {
    const email = this.email.trim();
    if (!EMAIL_RE.test(email) || this.searching()) return;
    this.searching.set(true);
    this.error.set(null);
    this.notice.set(null);
    this.ledger.searchFriendByEmail(email).subscribe({
      next: (res) => {
        this.searching.set(false);
        this.result.set(res);
      },
      error: (err) => {
        this.searching.set(false);
        this.result.set(null);
        this.error.set(apiErrorMessage(err, t('Search failed. Try again.')));
      },
    });
  }

  /** Re-run the lookup without clearing the confirmation message or invite link. */
  private refreshResult(email: string): void {
    this.ledger.searchFriendByEmail(email).subscribe({
      next: (res) => this.result.set(res),
      error: () => undefined,
    });
  }

  send(): void {
    const found = this.result();
    if (!found || this.sending()) return;
    this.sending.set(true);
    this.error.set(null);
    this.ledger.sendFriendRequest(found.email, found.found ? null : this.inviteName.trim() || null).subscribe({
      next: (res) => {
        this.sending.set(false);
        this.notice.set(res);
        this.inviteName = '';
        if (res.outcome === 'accepted') this.openHistory(res);
        this.refreshResult(found.email);
        this.loadRequests();
      },
      error: (err) => {
        this.sending.set(false);
        this.error.set(apiErrorMessage(err, t('Could not send the request.')));
      },
    });
  }

  accept(req: FriendRequestPublic): void {
    this.busyId.set(req.id);
    this.ledger.acceptFriendRequest(req.id).subscribe({
      next: (res) => {
        this.busyId.set(null);
        this.notice.set(res);
        this.loadRequests();
        this.openHistory(res);
      },
      error: (err) => {
        this.busyId.set(null);
        this.error.set(apiErrorMessage(err, t('Could not accept.')));
      },
    });
  }

  /** Once you are friends, jump to your shared history with them. */
  private openHistory(res: FriendRequestResult): void {
    if (res.person_id) void this.router.navigateByUrl(`/friends/${res.person_id}`);
  }

  decline(req: FriendRequestPublic): void {
    this.busyId.set(req.id);
    this.ledger.declineFriendRequest(req.id).subscribe({
      next: () => {
        this.busyId.set(null);
        this.loadRequests();
      },
      error: (err) => {
        this.busyId.set(null);
        this.error.set(apiErrorMessage(err, t('Could not decline.')));
      },
    });
  }

  cancel(req: Pick<FriendRequestPublic, 'id'>): void {
    this.busyId.set(req.id);
    this.ledger.cancelFriendRequest(req.id).subscribe({
      next: () => {
        this.busyId.set(null);
        this.loadRequests();
        if (this.result()) this.search();
      },
      error: (err) => {
        this.busyId.set(null);
        this.error.set(apiErrorMessage(err, t('Could not cancel.')));
      },
    });
  }

  async copyLink(link: string): Promise<void> {
    try {
      await navigator.clipboard.writeText(link);
      this.copied.set(true);
      setTimeout(() => this.copied.set(false), 2000);
    } catch {
      this.error.set(t('Could not copy. Select the link and copy it manually.'));
    }
  }

  emailLabel(status: FriendRequestPublic['email_status']): string {
    switch (status) {
      case 'sent':
        return t('Email sent');
      case 'failed':
        return t('Email failed');
      case 'not_configured':
        return t('Email not set up');
      default:
        return t('In-app only');
    }
  }
}
