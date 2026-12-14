import { CurrencyPipe, DecimalPipe } from '@angular/common';
import { Component, OnInit, computed, inject, signal } from '@angular/core';

import { apiErrorMessage } from '../../core/api/api-status.service';
import { LedgerService } from '../../core/api/ledger.service';
import { MonthlyReport } from '../../core/api/ledger.models';
import { CurrencyService } from '../../core/currency/currency.service';
import { EmptyStateComponent } from '../../shared/empty-state/empty-state.component';
import { SkeletonComponent } from '../../shared/skeleton/skeleton.component';

/** Where the month went: totals, month-over-month change and a per-category breakdown. */
@Component({
  selector: 'app-reports',
  standalone: true,
  imports: [CurrencyPipe, DecimalPipe, EmptyStateComponent, SkeletonComponent],
  template: `
    <section class="page">
      <header class="topbar">
        <h1>Reports</h1>
        <div class="months">
          <button type="button" class="icon-btn" (click)="shift(-1)" aria-label="Previous month">
            <span class="material-symbols-outlined">chevron_left</span>
          </button>
          <strong>{{ label() }}</strong>
          <button type="button" class="icon-btn" (click)="shift(1)" [disabled]="isCurrent()" aria-label="Next month">
            <span class="material-symbols-outlined">chevron_right</span>
          </button>
        </div>
      </header>

      @if (error()) {
        <p class="error" role="alert">{{ error() }}</p>
      }

      @if (report(); as r) {
        <article class="eq-card totals">
          <div>
            <p class="eq-label">Spent</p>
            <p class="big">{{ r.spent | currency: cur.code() : 'symbol-narrow' : '1.0-0' }}</p>
            @if (r.change_pct !== null) {
              <p class="delta" [class.up]="r.change_pct > 0" [class.down]="r.change_pct < 0">
                {{ r.change_pct > 0 ? '▲' : r.change_pct < 0 ? '▼' : '' }}
                {{ abs(r.change_pct) | number: '1.0-0' }}% vs last month
              </p>
            } @else {
              <p class="muted">No spending last month to compare</p>
            }
          </div>
          <div class="side">
            <p class="eq-label">Income</p>
            <p class="amt">{{ r.income | currency: cur.code() : 'symbol-narrow' : '1.0-0' }}</p>
            <p class="eq-label">Net</p>
            <p class="amt" [class.neg]="+r.net < 0">{{ r.net | currency: cur.code() : 'symbol-narrow' : '1.0-0' }}</p>
          </div>
        </article>

        @if (r.categories.length === 0) {
          <app-empty-state icon="insights" title="Nothing spent this month" body="Add an expense and it will show up here." />
        } @else {
          <article class="eq-card cats">
            <h3>By category</h3>
            <ul>
              @for (c of r.categories; track c.category_id) {
                <li>
                  <div class="line">
                    <span class="name">{{ c.name }}</span>
                    <span class="val">{{ c.amount | currency: cur.code() : 'symbol-narrow' : '1.0-0' }}</span>
                  </div>
                  <div class="bar"><span [style.width.%]="c.share_pct"></span></div>
                  <small class="muted">
                    {{ c.share_pct | number: '1.0-0' }}% of spend
                    @if (+c.previous_amount > 0 || +c.amount > 0) {
                      · last month {{ c.previous_amount | currency: cur.code() : 'symbol-narrow' : '1.0-0' }}
                    }
                  </small>
                </li>
              }
            </ul>
          </article>
        }
      } @else if (loading()) {
        <app-skeleton variant="card" [count]="2" />
      }
    </section>
  `,
  styles: `
    .page { max-width: 720px; margin: 0 auto; padding: 1rem var(--eq-margin, 16px); display: grid; gap: 1rem; }
    .topbar { display: flex; align-items: center; justify-content: space-between; gap: 0.5rem; flex-wrap: wrap; }
    h1 { margin: 0; font-size: 22px; }
    h3 { margin: 0 0 0.75rem; font-size: 15px; }
    .months { display: flex; align-items: center; gap: 0.25rem; }
    .months strong { min-width: 7.5rem; text-align: center; font-size: 14px; }
    .icon-btn { border: 0; background: var(--eq-surface-container-high); color: inherit; border-radius: 50%; width: 36px; height: 36px; display: grid; place-items: center; cursor: pointer; }
    .icon-btn:disabled { opacity: 0.35; cursor: default; }
    .totals { display: flex; justify-content: space-between; gap: 1rem; padding: 1rem; }
    .big { margin: 0.1rem 0; font-size: 30px; font-weight: 700; }
    .amt { margin: 0 0 0.5rem; font-weight: 600; }
    .amt.neg { color: var(--eq-error, #ba1a1a); }
    .side { text-align: right; }
    .eq-label { margin: 0; }
    .delta { margin: 0; font-size: 13px; font-weight: 600; }
    .delta.up { color: var(--eq-error, #ba1a1a); }
    .delta.down { color: var(--eq-secondary, #0a7a4f); }
    .muted { margin: 0; color: var(--eq-on-surface-variant); font-size: 12px; }
    .cats { padding: 1rem; }
    ul { list-style: none; margin: 0; padding: 0; display: grid; gap: 0.9rem; }
    .line { display: flex; justify-content: space-between; gap: 0.5rem; font-size: 14px; }
    .val { font-weight: 600; }
    .bar { height: 8px; border-radius: 999px; background: var(--eq-surface-container-high); margin: 0.3rem 0; overflow: hidden; }
    .bar span { display: block; height: 100%; border-radius: inherit; background: var(--eq-secondary, #0a7a4f); }
    .error { color: var(--eq-error, #ba1a1a); }
  `,
})
export class ReportsComponent implements OnInit {
  protected readonly cur = inject(CurrencyService);
  private readonly ledger = inject(LedgerService);

  private readonly today = new Date();
  readonly year = signal(this.today.getFullYear());
  readonly month = signal(this.today.getMonth() + 1);
  readonly report = signal<MonthlyReport | null>(null);
  readonly loading = signal(true);
  readonly error = signal<string | null>(null);

  readonly label = computed(() =>
    new Date(this.year(), this.month() - 1, 1).toLocaleDateString(undefined, { month: 'long', year: 'numeric' }),
  );
  readonly isCurrent = computed(
    () => this.year() === this.today.getFullYear() && this.month() === this.today.getMonth() + 1,
  );

  abs = Math.abs;

  ngOnInit(): void {
    this.load();
  }

  shift(delta: number): void {
    const d = new Date(this.year(), this.month() - 1 + delta, 1);
    this.year.set(d.getFullYear());
    this.month.set(d.getMonth() + 1);
    this.load();
  }

  private load(): void {
    this.loading.set(true);
    this.error.set(null);
    this.ledger.monthlyReport(this.year(), this.month()).subscribe({
      next: (r) => {
        this.report.set(r);
        this.loading.set(false);
      },
      error: (e) => {
        this.error.set(apiErrorMessage(e, 'Could not load the report'));
        this.loading.set(false);
      },
    });
  }
}
