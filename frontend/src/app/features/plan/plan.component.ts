import { Component, OnInit, computed, inject } from '@angular/core';
import { RouterLink } from '@angular/router';

import { t } from '../../core/i18n/t';
import { TPipe } from '../../core/i18n/t.pipe';
import { PlanService } from '../../core/plan/plan.service';

interface PlanRow {
  feature: string;
  free: string;
  plus: string;
}

/** What the free plan includes and what USplit Plus will add. Plus can't be bought yet. */
@Component({
  selector: 'app-plan',
  standalone: true,
  imports: [TPipe, RouterLink],
  template: `
    <section class="page">
      <header class="topbar">
        <a routerLink="/more" class="icon-btn back" [attr.aria-label]="'Back' | t">
          <span class="material-symbols-outlined flip">arrow_back</span>
        </a>
        <h1>{{ 'Plans' | t }}</h1>
      </header>

      @if (plan.status(); as s) {
        @if (s.enabled) {
        <p class="current" role="status">
          <span class="material-symbols-outlined">workspace_premium</span>
          {{ s.plan === 'plus' ? ('You are on USplit Plus.' | t) : ('You are on the free plan.' | t) }}
        </p>

        <article class="eq-card">
          <table>
            <thead>
              <tr>
                <th scope="col"><span class="sr">{{ 'Feature' | t }}</span></th>
                <th scope="col" [class.mine]="s.plan !== 'plus'">{{ 'Free' | t }}</th>
                <th scope="col" [class.mine]="s.plan === 'plus'">Plus</th>
              </tr>
            </thead>
            <tbody>
              @for (row of rows(); track row.feature) {
                <tr>
                  <th scope="row">{{ row.feature }}</th>
                  <td>{{ row.free }}</td>
                  <td>{{ row.plus }}</td>
                </tr>
              }
            </tbody>
          </table>
        </article>

        @if (s.plan !== 'plus') {
          <p class="note">{{ "USplit Plus is coming soon. You can't buy it yet and nothing is charged." | t }}</p>
        }
        <p class="note">{{ "Reaching a limit never removes anything you've saved." | t }}</p>
        <p class="note">{{ 'Always free: expenses and splitting, friends, settling up, WhatsApp messages, app lock, data export and account deletion.' | t }}</p>
        } @else {
          <p class="note">{{ 'There are no plan limits right now.' | t }}</p>
        }
      } @else {
        <p class="note">{{ "Plan details aren't available right now." | t }}</p>
      }
    </section>
  `,
  styles: `
    .page { max-width: 720px; margin: 0 auto; padding: 1rem var(--eq-margin, 16px); display: grid; gap: 1rem; }
    .topbar { display: flex; align-items: center; gap: 0.5rem; }
    .icon-btn { width: 40px; height: 40px; display: grid; place-items: center; border-radius: 50%; color: inherit; text-decoration: none; }
    h1 { margin: 0; font-size: 22px; }
    .current { display: flex; align-items: center; gap: 0.5rem; margin: 0; font-weight: 600; }
    .current span { color: var(--eq-secondary); }
    .eq-card { padding: 0.25rem 0.75rem; }
    table { width: 100%; border-collapse: collapse; font-size: 13px; }
    th, td { padding: 0.65rem 0.25rem; text-align: start; vertical-align: top; }
    thead th { font-size: 12px; color: var(--eq-on-surface-variant); }
    thead th.mine { color: var(--eq-secondary); }
    tbody tr { border-top: 1px solid var(--eq-surface-container-high); }
    tbody th { font-weight: 600; width: 46%; }
    td { color: var(--eq-on-surface-variant); }
    .sr { position: absolute; width: 1px; height: 1px; overflow: hidden; clip-path: inset(50%); }
    .note { margin: 0; font-size: 13px; color: var(--eq-on-surface-variant); }
  `,
})
export class PlanComponent implements OnInit {
  protected readonly plan = inject(PlanService);

  readonly rows = computed<PlanRow[]>(() => {
    const s = this.plan.status();
    if (!s) return [];
    const free = s.free;
    const unlimited = t('Unlimited');
    const aMonth = (n: number | null) => t('{0} a month', n ?? 0);
    return [
      { feature: t('AI expense entries'), free: t('{0} a day', s.ai_free), plus: t('{0} a day', s.ai_plus) },
      { feature: t('Active trips and groups'), free: String(free.trips), plus: unlimited },
      { feature: t('Repeating payments'), free: String(free.recurring), plus: unlimited },
      { feature: t('Category budgets'), free: aMonth(free.budgets), plus: unlimited },
      { feature: t('Savings goals'), free: String(free.goals), plus: unlimited },
      { feature: t('Reports'), free: t('Last {0} months', free.report_months ?? 0), plus: t('All history') },
      { feature: t('In-app and email reminders'), free: aMonth(free.reminders), plus: unlimited },
    ];
  });

  ngOnInit(): void {
    this.plan.load();
  }
}
