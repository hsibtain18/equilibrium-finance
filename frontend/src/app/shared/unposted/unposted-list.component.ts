import { DatePipe } from '@angular/common';
import { Component, computed, inject, input, output, signal } from '@angular/core';
import { RouterLink } from '@angular/router';

import { ApiStatusService } from '../../core/api/api-status.service';
import { t } from '../../core/i18n/t';
import { TPipe } from '../../core/i18n/t.pipe';
import { OfflineSyncService } from '../../core/offline/offline-sync.service';
import { WaitingEntry } from '../../core/offline/waiting-entry';
import { MoneyPipe } from '../money/money.pipe';
import { ToastService } from '../toast/toast.service';

/** Entries saved on this phone, listed until the server has them. Shows nothing when there are none. */
@Component({
  selector: 'app-unposted-list',
  standalone: true,
  imports: [TPipe, DatePipe, MoneyPipe, RouterLink],
  template: `
    @if (offline.waiting().length) {
      <article class="eq-card unposted" [attr.aria-label]="'Not posted yet ({0})' | t: offline.waiting().length">
        <div class="head">
          <span class="material-symbols-outlined">cloud_off</span>
          <strong>{{ 'Not posted yet ({0})' | t: offline.waiting().length }}</strong>
          <button type="button" class="sync" [disabled]="syncing() || api.offline()" (click)="syncNow()">
            {{ syncing() ? ('Syncing…' | t) : ('Sync now' | t) }}
          </button>
        </div>
        <ul>
          @for (w of shown(); track w.id) {
            <li>
              <span class="label">
                {{ w.label }}
                <small>
                  {{ w.date | date: 'd MMM' }}
                  @if (w.people) {
                    · {{ 'split with {0}' | t: w.people }}
                  }
                </small>
                @if (w.failed) {
                  <small class="bad">{{ w.failed }}</small>
                }
              </span>
              <span class="amt" [class.in]="w.type === 'income'">
                {{ hidden() ? '••••' : (signed(w) | money: undefined : w.type !== 'transfer') }}
              </span>
              @if (removable()) {
                <button type="button" class="icon-btn" [attr.aria-label]="'Delete unsent entry' | t" (click)="remove.emit(w.id)">
                  <span class="material-symbols-outlined">delete</span>
                </button>
              }
            </li>
          }
        </ul>
        @if (offline.waiting().length > shown().length) {
          <a class="all" routerLink="/transactions">{{ 'See all ({0})' | t: offline.waiting().length }}</a>
        }
        <p class="hint">{{ "Sent when you're connected. Balances and totals don't include them yet." | t }}</p>
      </article>
    }
  `,
  styles: `
    .unposted {
      padding: 0.85rem 0.95rem;
      display: grid;
      gap: 0.55rem;
      border-inline-start: 3px solid var(--eq-secondary);
    }
    .head {
      display: flex;
      align-items: center;
      gap: 0.5rem;
    }
    .head .material-symbols-outlined {
      font-size: 20px;
      color: var(--eq-on-surface-variant);
    }
    .head strong {
      flex: 1;
      font-size: 14px;
    }
    .sync {
      min-height: 32px;
      padding: 0 0.8rem;
      border: 0;
      border-radius: 999px;
      background: var(--eq-surface-container-high);
      color: var(--eq-primary);
      font-weight: 600;
      font-size: 12px;
      cursor: pointer;
    }
    .sync:disabled {
      opacity: 0.5;
      cursor: default;
    }
    ul {
      list-style: none;
      margin: 0;
      padding: 0;
      display: grid;
      gap: 0.4rem;
    }
    li {
      display: flex;
      align-items: center;
      gap: 0.75rem;
      font-size: 14px;
    }
    .label {
      flex: 1;
      min-width: 0;
    }
    small {
      display: block;
      color: var(--eq-on-surface-variant);
      font-size: 12px;
    }
    small.bad {
      color: var(--eq-error);
    }
    .amt {
      font-weight: 700;
      white-space: nowrap;
    }
    .amt.in {
      color: var(--eq-secondary);
    }
    .all {
      font-size: 13px;
      font-weight: 600;
      color: var(--eq-primary);
      text-decoration: none;
    }
    .hint {
      margin: 0;
      font-size: 12px;
      color: var(--eq-on-surface-variant);
    }
  `,
})
export class UnpostedListComponent {
  protected readonly offline = inject(OfflineSyncService);
  protected readonly api = inject(ApiStatusService);
  private readonly toast = inject(ToastService);

  readonly limit = input<number | null>(null);
  readonly removable = input(false);
  /** Follows the "hide balances" switch on Home. */
  readonly hidden = input(false);
  readonly remove = output<string>();

  readonly syncing = signal(false);
  readonly shown = computed(() => this.offline.waiting().slice(0, this.limit() ?? undefined));

  signed(w: WaitingEntry): number {
    return w.type === 'expense' ? -w.amount : w.amount;
  }

  syncNow(): void {
    if (this.syncing()) return;
    this.syncing.set(true);
    this.offline.syncNow().subscribe({
      next: (res) => {
        this.syncing.set(false);
        if (!res.pushed && this.offline.waiting().some((w) => !w.failed)) {
          this.toast.error(t("Couldn't reach the server. It will keep trying."));
        }
      },
      error: () => this.syncing.set(false),
    });
  }
}
