import { Component, OnInit, computed, inject } from '@angular/core';
import { RouterLink } from '@angular/router';
import { t } from '../../core/i18n/t';
import { TPipe } from '../../core/i18n/t.pipe';
import { PlanService } from '../../core/plan/plan.service';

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
  imports: [TPipe, RouterLink],
  template: `
    <section class="page">
      <header class="topbar"><h1>{{ 'More' | t }}</h1></header>
      <ul class="list eq-card">
        @for (item of items(); track item.path) {
          <li>
            <a class="row" [routerLink]="item.path">
              <span class="ico"><span class="material-symbols-outlined">{{ item.icon }}</span></span>
              <span class="txt">
                <strong>{{ item.title }}</strong>
                <small>{{ item.hint }}</small>
              </span>
              <span class="material-symbols-outlined chev flip">chevron_right</span>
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
export class MoreComponent implements OnInit {
  private readonly plan = inject(PlanService);

  private readonly all: MoreItem[] = [
    { path: '/transactions', icon: 'receipt_long', title: t('Transactions'), hint: t('Search, filter and export') },
    { path: '/import', icon: 'upload_file', title: t('Import statement'), hint: t('Bank or card statement: PDF, Excel or CSV') },
    { path: '/budgets', icon: 'donut_large', title: t('Budgets & goals'), hint: t('Monthly limits and savings goals') },
    { path: '/reports', icon: 'insights', title: t('Reports'), hint: t('Where your money went, month by month') },
    { path: '/groups', icon: 'luggage', title: t('Trips & groups'), hint: t('Shared ledgers and settling up') },
    { path: '/recurring', icon: 'event_repeat', title: t('Recurring'), hint: t('Bills and income on a schedule') },
    { path: '/plan', icon: 'workspace_premium', title: t('Plans'), hint: t('What the free plan includes') },
    { path: '/settings', icon: 'settings', title: t('Settings'), hint: t('Profile, country, notifications') },
    { path: '/categories/new', icon: 'category', title: t('Categories'), hint: t('Add, rename or delete') },
  ];

  /** Plans are only worth showing while the free plan has limits. */
  readonly items = computed(() => this.all.filter((item) => item.path !== '/plan' || this.plan.status()?.enabled));

  ngOnInit(): void {
    this.plan.load();
  }
}
