import { Component, computed, inject, input } from '@angular/core';
import { RouterLink } from '@angular/router';

import { PlanKind } from '../../core/api/ledger.models';
import { t } from '../../core/i18n/t';
import { TPipe } from '../../core/i18n/t.pipe';
import { PlanService } from '../../core/plan/plan.service';

/** "Free plan: 1 of 2 used", with a way to the plans. Shows nothing when there is no limit. */
@Component({
  selector: 'app-plan-hint',
  standalone: true,
  imports: [TPipe, RouterLink],
  template: `
    @if (text(); as line) {
      <p>{{ line }} <a routerLink="/plan">{{ 'See plans' | t }}</a></p>
    }
  `,
  styles: `
    p { margin: 0; font-size: 12px; color: var(--eq-on-surface-variant); }
    a { color: var(--eq-secondary); font-weight: 600; text-decoration: none; white-space: nowrap; margin-inline-start: 0.35rem; }
  `,
})
export class PlanHintComponent {
  private readonly plan = inject(PlanService);
  readonly kind = input.required<PlanKind | 'reports'>();
  /** How many are used; when left out, the server's count. */
  readonly used = input<number>();

  readonly text = computed(() => {
    const kind = this.kind();
    if (kind === 'reports') {
      const months = this.plan.limit('report_months');
      return months === null ? null : t('The free plan shows the last {0} months.', months);
    }
    const limit = this.plan.limit(kind);
    if (limit === null) return null;
    const used = this.used() ?? this.plan.status()?.used[kind] ?? 0;
    if (kind === 'reminders') return t('{0} of {1} free reminders used this month.', Math.min(used, limit), limit);
    return t('Free plan: {0} of {1} used.', used, limit);
  });
}
