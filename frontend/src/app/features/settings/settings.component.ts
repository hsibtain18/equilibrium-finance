import { Component, OnInit, inject, signal } from '@angular/core';
import { RouterLink } from '@angular/router';

import { NotificationPublic, OfflineDraftPublic } from '../../core/api/ledger.models';
import { LedgerService } from '../../core/api/ledger.service';
import { AuthService } from '../../core/auth/auth.service';
import { ThemeService } from '../../core/theme/theme.service';

@Component({
  selector: 'app-settings',
  standalone: true,
  imports: [RouterLink],
  templateUrl: './settings.component.html',
  styleUrl: './settings.component.scss',
})
export class SettingsComponent implements OnInit {
  private readonly ledger = inject(LedgerService);
  private readonly auth = inject(AuthService);
  readonly theme = inject(ThemeService);

  readonly notifications = signal<NotificationPublic[]>([]);
  readonly drafts = signal<OfflineDraftPublic[]>([]);
  readonly message = signal<string | null>(null);
  readonly error = signal<string | null>(null);

  ngOnInit(): void {
    this.reload();
  }

  reload(): void {
    this.ledger.listNotifications().subscribe((n) => this.notifications.set(n));
    this.ledger.listOfflineDrafts().subscribe((d) => this.drafts.set(d));
  }

  enablePush(): void {
    this.ledger.registerPush(`web-${crypto.randomUUID()}`).subscribe({
      next: () => {
        this.message.set('Push registration stub saved');
        this.reload();
      },
      error: () => this.error.set('Push register failed'),
    });
  }

  queueDraft(): void {
    const payload = {
      kind: 'expense',
      account_id: prompt('Account UUID for draft expense'),
      amount: prompt('Amount', '500'),
      occurred_on: new Date().toISOString().slice(0, 10),
      note: 'Offline draft',
      tags: 'offline',
    };
    if (!payload.account_id || !payload.amount) return;
    this.ledger.queueOfflineDraft(JSON.stringify(payload)).subscribe({
      next: () => {
        this.message.set('Draft queued');
        this.reload();
      },
      error: (err) => this.error.set(err?.error?.detail ?? 'Queue failed'),
    });
  }

  pushDrafts(): void {
    this.ledger.pushOfflineDrafts().subscribe({
      next: (res) => {
        this.message.set(`Pushed ${res.pushed}/${res.total}`);
        this.reload();
      },
      error: () => this.error.set('Push drafts failed'),
    });
  }

  markRead(id: string): void {
    this.ledger.markNotificationRead(id).subscribe({ next: () => this.reload() });
  }

  logout(): void {
    this.auth.logout();
  }
}
