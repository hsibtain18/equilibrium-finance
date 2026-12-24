import { Component } from '@angular/core';
import { RouterLink } from '@angular/router';

interface MoreItem {
  path: string;
  icon: string;
  title: string;
  hint: string;
}

/** Everything that doesn't have its own tab, one tap away on the phone's bottom bar. */
@Component({
  selector: 'app-more',
  standalone: true,
  imports: [RouterLink],
  template: `
    <section class="page">
      <header class="topbar"><h1>More</h1></header>
      <ul class="list eq-card">
        @for (item of items; track item.path) {
          <li>
            <a class="row" [routerLink]="item.path">
              <span class="ico"><span class="material-symbols-outlined">{{ item.icon }}</span></span>
              <span class="txt">
                <strong>{{ item.title }}</strong>
                <small>{{ item.hint }}</small>
              </span>
              <span class="material-symbols-outlined chev">chevron_right</span>
            </a>
          </li>
        }
      </ul>
    </section>
  `,
  styles: `
    .page {
      max-width: 720px;
      margin: 0 auto;
      padding: 1rem var(--eq-margin, 16px);
      display: grid;
      gap: 1rem;
    }
    h1 {
      margin: 0;
      font-size: 22px;
    }
    .list {
      list-style: none;
      margin: 0;
      padding: 0.25rem;
    }
    .row {
      display: flex;
      align-items: center;
      gap: 0.85rem;
      min-height: 56px;
      padding: 0.5rem 0.75rem;
      border-radius: 14px;
      color: inherit;
      text-decoration: none;
    }
    .row:active,
    .row:hover {
      background: var(--eq-surface-container-high);
    }
    .ico {
      width: 40px;
      height: 40px;
      flex: none;
      display: grid;
      place-items: center;
      border-radius: 12px;
      background: var(--eq-surface-container-high);
      color: var(--eq-secondary);
    }
    .txt {
      flex: 1;
      display: grid;
      min-width: 0;
    }
    small {
      color: var(--eq-on-surface-variant);
      font-size: 12px;
    }
    .chev {
      color: var(--eq-on-surface-variant);
    }
  `,
})
export class MoreComponent {
  readonly items: MoreItem[] = [
    { path: '/transactions', icon: 'receipt_long', title: 'Transactions', hint: 'Search, filter and export' },
    { path: '/budgets', icon: 'donut_large', title: 'Budgets & goals', hint: 'Monthly limits and savings goals' },
    { path: '/reports', icon: 'insights', title: 'Reports', hint: 'Where your money went, month by month' },
    { path: '/groups', icon: 'luggage', title: 'Trips & groups', hint: 'Shared ledgers and settling up' },
    { path: '/recurring', icon: 'event_repeat', title: 'Recurring', hint: 'Bills and income on a schedule' },
    { path: '/settings', icon: 'settings', title: 'Settings', hint: 'Profile, country, notifications' },
    { path: '/categories/new', icon: 'category', title: 'Categories', hint: 'Add, rename or delete' },
  ];
}
