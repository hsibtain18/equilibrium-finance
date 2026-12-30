import { Component, OnInit, computed, inject, signal } from '@angular/core';
import { Subscription } from 'rxjs';

import { apiErrorMessage } from '../../core/api/api-status.service';
import { LedgerService } from '../../core/api/ledger.service';
import { MonthlyReport, RangeReport } from '../../core/api/ledger.models';
import { CurrencyService } from '../../core/currency/currency.service';
import { EmptyStateComponent } from '../../shared/empty-state/empty-state.component';
import { SkeletonComponent } from '../../shared/skeleton/skeleton.component';
import { MoneyPipe } from '../../shared/money/money.pipe';
import { localToday } from '../../shared/date/local-date';
import { dateLocale, t } from '../../core/i18n/t';
import { TPipe } from '../../core/i18n/t.pipe';
import { PlanService, limitMessage } from '../../core/plan/plan.service';
import { PlanHintComponent } from '../../shared/plan-hint/plan-hint.component';

/** Where the month went: totals, month-over-month change and a per-category breakdown. */
@Component({
  selector: 'app-reports',
  standalone: true,
  imports: [TPipe, MoneyPipe, EmptyStateComponent, SkeletonComponent, PlanHintComponent],
  template: `
    <section class="page">
      <header class="topbar">
        <h1>{{ 'Reports' | t }}</h1>
        @if (span() === 'month') {
        <div class="months">
          <button type="button" class="icon-btn" (click)="shift(-1)" [attr.aria-label]="'Previous month' | t">
            <span class="material-symbols-outlined flip">chevron_left</span>
          </button>
          <strong>{{ label() }}</strong>
          <button type="button" class="icon-btn" (click)="shift(1)" [disabled]="isCurrent()" [attr.aria-label]="'Next month' | t">
            <span class="material-symbols-outlined flip">chevron_right</span>
          </button>
        </div>
        }
      </header>

      <div class="spans" role="group" [attr.aria-label]="'Period' | t">
        @for (s of spans; track s.id) {
          <button type="button" [class.on]="span() === s.id" [attr.aria-pressed]="span() === s.id" (click)="pick(s.id)">
            {{ s.label }}
          </button>
        }
      </div>

      <app-plan-hint kind="reports" />

      @if (span() === 'custom') {
        <div class="custom">
          <label>{{ 'From' | t }} <input #from type="date" [value]="dateFrom()" [max]="dateTo()" (change)="setDates(from.value, dateTo())" /></label>
          <label>{{ 'To' | t }} <input #to type="date" [value]="dateTo()" [min]="dateFrom()" (change)="setDates(dateFrom(), to.value)" /></label>
        </div>
      }

      @if (error()) {
        <p class="error" role="alert">{{ error() }}</p>
      }

      @if (span() === 'month' && report(); as r) {
        <article class="eq-card totals">
          <div>
            <p class="eq-label">{{ 'Spent' | t }}</p>
            <p class="big">{{ r.spent | money }}</p>
            @if (r.change_pct !== null) {
              <p class="delta" [class.up]="r.change_pct > 0" [class.down]="r.change_pct < 0">
                {{ '{0} {1}% vs last month' | t: (r.change_pct > 0 ? '▲' : r.change_pct < 0 ? '▼' : '') : change(r.change_pct) }}
              </p>
            } @else {
              <p class="muted">{{ 'No spending last month to compare' | t }}</p>
            }
          </div>
          <div class="side">
            <p class="eq-label">{{ 'Income' | t }}</p>
            <p class="amt">{{ r.income | money }}</p>
            <p class="eq-label">{{ 'Net' | t }}</p>
            <p class="amt" [class.neg]="+r.net < 0">{{ r.net | money }}</p>
          </div>
        </article>

        @if (r.categories.length === 0) {
          <app-empty-state icon="insights" [title]="'Nothing spent this month' | t" [body]="'Add an expense and it will show up here.' | t" />
        } @else {
          <article class="eq-card cats">
            <h3>{{ 'By category' | t }}</h3>
            <ul>
              @for (c of r.categories; track c.category_id) {
                <li>
                  <div class="line">
                    <span class="name">{{ c.name | t }}</span>
                    <span class="val">{{ c.amount | money }}</span>
                  </div>
                  <div class="bar"><span [style.width.%]="c.share_pct"></span></div>
                  <small class="muted">
                    {{ '{0}% of spend' | t: share(c.share_pct) }}
                    @if (+c.previous_amount > 0 || +c.amount > 0) {
                      {{ '· last month {0}' | t: (c.previous_amount | money) }}
                    }
                  </small>
                </li>
              }
            </ul>
          </article>
        }
      }
      @if (span() !== 'month' && range(); as r) {
        <article class="eq-card totals">
          <div>
            <p class="eq-label">{{ 'Spent' | t }}</p>
            <p class="big">{{ r.spent | money }}</p>
            <p class="muted">{{ 'About {0} a month' | t: (average(r) | money) }}</p>
          </div>
          <div class="side">
            <p class="eq-label">{{ 'Income' | t }}</p>
            <p class="amt">{{ r.income | money }}</p>
            <p class="eq-label">{{ 'Net' | t }}</p>
            <p class="amt" [class.neg]="+r.net < 0">{{ r.net | money }}</p>
          </div>
        </article>

        @if (r.months.length > 1) {
          <article class="eq-card cats">
            <h3>{{ 'Spending by month' | t }}</h3>
            <ul>
              @for (m of r.months; track m.month) {
                <li>
                  <div class="line">
                    <span>{{ monthName(m.month) }}</span>
                    <span class="val">{{ m.spent | money }}</span>
                  </div>
                  <div class="bar"><span [style.width.%]="height(m.spent, r)"></span></div>
                  @if (+m.income > 0) {
                    <small class="muted">{{ 'Income {0}' | t: (m.income | money) }}</small>
                  }
                </li>
              }
            </ul>
          </article>
        }

        @if (r.categories.length === 0) {
          <app-empty-state icon="insights" [title]="'Nothing spent in this period' | t" [body]="'Try a longer period.' | t" />
        } @else {
          <article class="eq-card cats">
            <h3>{{ 'By category' | t }}</h3>
            <ul>
              @for (c of r.categories; track c.category_id) {
                <li>
                  <div class="line">
                    <span>{{ c.name | t }}</span>
                    <span class="val">{{ c.amount | money }}</span>
                  </div>
                  <div class="bar"><span [style.width.%]="c.share_pct"></span></div>
                  <small class="muted">{{ '{0}% of spend' | t: share(c.share_pct) }}</small>
                </li>
              }
            </ul>
          </article>
        }
      } @else if (loading() && (span() !== 'month' || !report())) {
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
    .totals { display: flex; justify-content: space-between; flex-wrap: wrap; gap: 0.5rem 1rem; padding: 1rem; }
    .big { margin: 0.1rem 0; font-size: clamp(22px, 7.5vw, 30px); font-weight: 700; }
    .amt { margin: 0 0 0.5rem; font-weight: 600; }
    .amt.neg { color: var(--eq-error, #ba1a1a); }
    .side { margin-inline-start: auto; text-align: end; }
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
    .spans { display: flex; gap: 0.4rem; flex-wrap: wrap; }
    .spans button { min-height: 34px; padding: 0 0.8rem; border: 1px solid var(--eq-surface-container-high); border-radius: 999px; background: transparent; color: inherit; font: inherit; font-size: 13px; cursor: pointer; }
    .spans button.on { background: var(--eq-primary); border-color: var(--eq-primary); color: var(--eq-on-primary); }
    .custom { display: flex; gap: 0.75rem; flex-wrap: wrap; font-size: 13px; }
    .custom input { display: block; font: inherit; padding: 0.4rem; border: 1px solid var(--eq-surface-container-high); border-radius: 8px; background: transparent; color: inherit; }
  `,
})
export class ReportsComponent implements OnInit {
  protected readonly cur = inject(CurrencyService);
  private readonly ledger = inject(LedgerService);
  private readonly plan = inject(PlanService);

  private readonly today = new Date();
  readonly year = signal(this.today.getFullYear());
  readonly month = signal(this.today.getMonth() + 1);
  readonly report = signal<MonthlyReport | null>(null);
  readonly range = signal<RangeReport | null>(null);
  readonly spans = [
    { id: 'month', label: t('Month') },
    { id: '3', label: t('{0} months', 3) },
    { id: '6', label: t('{0} months', 6) },
    { id: '12', label: t('{0} months', 12) },
    { id: 'custom', label: t('Custom') },
  ] as const;
  readonly span = signal<'month' | '3' | '6' | '12' | 'custom'>('month');
  readonly dateFrom = signal(`${localToday().slice(0, 7)}-01`);
  readonly dateTo = signal(localToday());
  private request?: Subscription;
  readonly loading = signal(true);
  readonly error = signal<string | null>(null);

  readonly label = computed(() =>
    new Date(this.year(), this.month() - 1, 1).toLocaleDateString(dateLocale(), { month: 'long', year: 'numeric' }),
  );
  readonly isCurrent = computed(
    () => this.year() === this.today.getFullYear() && this.month() === this.today.getMonth() + 1,
  );

  /** A small share still shows as something, not "0%". */
  share(pct: number): string {
    return pct > 0 && pct < 1 ? '<1' : String(Math.round(pct));
  }

  /** After a nearly empty month the exact figure means nothing, so it stops at 999. */
  change(pct: number): string {
    const n = Math.round(Math.abs(pct));
    return n > 999 ? '999+' : String(n);
  }


  ngOnInit(): void {
    this.plan.load();
    this.load();
  }

  shift(delta: number): void {
    const d = new Date(this.year(), this.month() - 1 + delta, 1);
    const months = this.plan.limit('report_months');
    if (months !== null && d < new Date(this.today.getFullYear(), this.today.getMonth() - months + 1, 1)) {
      return void this.plan.explain(limitMessage('reports', months));
    }
    this.year.set(d.getFullYear());
    this.month.set(d.getMonth() + 1);
    this.load();
  }

  pick(span: 'month' | '3' | '6' | '12' | 'custom'): void {
    const months = this.plan.limit('report_months');
    if (months !== null && span !== 'month' && (span === 'custom' || Number(span) > months)) {
      return void this.plan.explain(limitMessage('reports', months));
    }
    this.span.set(span);
    if (span !== 'month' && span !== 'custom') {
      const start = new Date(this.today.getFullYear(), this.today.getMonth() - Number(span) + 1, 1);
      const month = String(start.getMonth() + 1).padStart(2, '0');
      this.dateFrom.set(`${start.getFullYear()}-${month}-01`);
      this.dateTo.set(localToday());
    }
    this.load();
  }

  setDates(from: string, to: string): void {
    if (!from || !to || from > to) return;
    this.dateFrom.set(from);
    this.dateTo.set(to);
    this.load();
  }

  average(r: RangeReport): number {
    return Math.round(Number(r.spent) / Math.max(1, r.months.length));
  }

  /** Bar length against the biggest month shown. */
  height(spent: number | string, r: RangeReport): number {
    const top = Math.max(...r.months.map((m) => Number(m.spent)));
    return top > 0 ? (Number(spent) / top) * 100 : 0;
  }

  monthName(key: string): string {
    const [year, month] = key.split('-').map(Number);
    return new Date(year, month - 1, 1).toLocaleDateString(dateLocale(), { month: 'short', year: 'numeric' });
  }

  private load(): void {
    this.loading.set(true);
    this.error.set(null);
    this.range.set(null);
    // A slow answer for the previous choice must not overwrite this one.
    this.request?.unsubscribe();
    const failed = (e: unknown): void => {
      this.error.set(apiErrorMessage(e, t('Could not load the report')));
      this.loading.set(false);
    };
    if (this.span() === 'month') {
      this.request = this.ledger.monthlyReport(this.year(), this.month()).subscribe({
        next: (r) => {
          this.report.set(r);
          this.loading.set(false);
        },
        error: failed,
      });
      return;
    }
    this.request = this.ledger.rangeReport(this.dateFrom(), this.dateTo()).subscribe({
      next: (r) => {
        this.range.set(r);
        this.loading.set(false);
      },
      error: failed,
    });
  }
}
