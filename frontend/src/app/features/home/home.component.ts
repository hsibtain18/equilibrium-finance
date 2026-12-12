import { CurrencyPipe, DatePipe, DecimalPipe, TitleCasePipe } from '@angular/common';
import { Component, DestroyRef, OnInit, computed, inject, signal } from '@angular/core';
import { takeUntilDestroyed } from '@angular/core/rxjs-interop';
import { ActivatedRoute, Router, RouterLink } from '@angular/router';

import { catchError, of } from 'rxjs';

import { AiAvailabilityService } from '../../core/api/ai-availability.service';
import { BudgetPublic, HomeSummary, NudgePublic, OnboardingStatus, SavingsPublic } from '../../core/api/ledger.models';
import { LedgerService } from '../../core/api/ledger.service';
import { AuthService } from '../../core/auth/auth.service';
import { UserPublic } from '../../core/auth/auth.models';
import { ThemeService } from '../../core/theme/theme.service';
import { ConfirmService } from '../../shared/confirm/confirm.service';
import { apiErrorMessage } from '../../core/api/api-status.service';

export const HOME_CACHE_PREFIX = 'eq.home.';

interface HomeCache {
  user: UserPublic | null;
  onboarding: OnboardingStatus | null;
  summary: HomeSummary | null;
  budgets: BudgetPublic[];
  savings: SavingsPublic[];
  hideBalances: boolean;
}

const TUTORIAL_STEPS = [
  {
    title: 'Welcome to Equilibrium',
    body: 'Track personal spending, shared trips, and IOUs in one PKR ledger built for Pakistan first.',
  },
  {
    title: 'Accounts & expenses',
    body: 'Add HBL, JazzCash, cash, or credit — then log expenses, income, and transfers between your own accounts.',
  },
  {
    title: 'Friends, trips & budgets',
    body: 'Split with friends, settle IOUs, run a Murree-style trip ledger, and keep monthly budgets on track.',
  },
  {
    title: 'Try sample data',
    body: 'Start empty, or populate Pakistan sample data to explore. Clear it anytime before you keep real transactions.',
  },
];

const TUTORIAL_STEPS = [
  {
    title: 'Welcome to Equilibrium',
    body: 'Track personal spending, shared trips, and IOUs in one PKR ledger built for Pakistan first.',
  },
  {
    title: 'Accounts & expenses',
    body: 'Add HBL, JazzCash, cash, or credit — then log expenses, income, and transfers between your own accounts.',
  },
  {
    title: 'Friends, trips & budgets',
    body: 'Split with friends, settle IOUs, run a Murree-style trip ledger, and keep monthly budgets on track.',
  },
  {
    title: 'Try sample data',
    body: 'Start empty, or populate Pakistan sample data to explore. Clear it anytime before you keep real transactions.',
  },
];

@Component({
  selector: 'app-home',
  standalone: true,
  imports: [CurrencyPipe, DatePipe, DecimalPipe, RouterLink, TitleCasePipe],
  templateUrl: './home.component.html',
  styleUrl: './home.component.scss',
})
export class HomeComponent implements OnInit {
  private readonly auth = inject(AuthService);
  private readonly ledger = inject(LedgerService);
  private readonly route = inject(ActivatedRoute);
  private readonly router = inject(Router);
  private readonly destroyRef = inject(DestroyRef);
  private readonly confirm = inject(ConfirmService);
  readonly theme = inject(ThemeService);
  readonly ai = inject(AiAvailabilityService);

  readonly user = signal<UserPublic | null>(null);
  readonly summary = signal<HomeSummary | null>(null);
  readonly budgets = signal<BudgetPublic[]>([]);
  readonly savings = signal<SavingsPublic[]>([]);
  readonly onboarding = signal<OnboardingStatus | null>(null);
  readonly loading = signal(true);
  readonly busy = signal(false);
  readonly error = signal<string | null>(null);
  readonly hideBalances = signal(false);
  readonly tutorialStep = signal(0);
  readonly showClearPrompt = signal(false);

  readonly tutorialSteps = TUTORIAL_STEPS;

  readonly nudges = signal<NudgePublic[]>([]);
  private readonly dismissedNudges = signal<string[]>(this.readDismissed());
  readonly visibleNudges = computed(() => {
    const dismissed = new Set(this.dismissedNudges());
    return this.nudges().filter((n) => !dismissed.has(n.id)).slice(0, 3);
  });

  readonly greeting = computed(() => {
    const hour = new Date().getHours();
    if (hour < 12) return 'Good morning';
    if (hour < 17) return 'Good afternoon';
    return 'Good evening';
  });

  readonly firstName = computed(() => {
    const name = this.user()?.full_name?.trim() || this.user()?.email || 'there';
    return name.split(/\s+/)[0];
  });

  readonly dateLine = computed(() => {
    const d = new Date();
    return d.toLocaleDateString('en-PK', {
      weekday: 'long',
      day: 'numeric',
      month: 'short',
    });
  });

  readonly budgetRollup = computed(() => {
    const rows = this.budgets();
    if (!rows.length) return null;
    const spent = rows.reduce((sum, b) => sum + this.amountNumber(b.spent_amount), 0);
    const limit = rows.reduce((sum, b) => sum + this.amountNumber(b.limit_amount), 0);
    const left = Math.max(limit - spent, 0);
    const pct = limit ? Math.min((spent / limit) * 100, 100) : 0;
    return { spent, limit, left, pct };
  });

  readonly topGoal = computed(() => this.savings()[0] ?? null);

  readonly showTutorial = computed(() => {
    const ob = this.onboarding();
    return !!ob && !ob.tutorial_completed;
  });

  readonly showEmpty = computed(() => {
    const ob = this.onboarding();
    return !!ob && ob.tutorial_completed && ob.is_empty && !ob.sample_data_active;
  });

  readonly showDashboard = computed(() => {
    const ob = this.onboarding();
    return !!ob && ob.tutorial_completed && !ob.is_empty;
  });

  ngOnInit(): void {
    this.ledger.changed.pipe(takeUntilDestroyed(this.destroyRef)).subscribe(() => this.reload());
    const lock = this.route.snapshot.queryParamMap.get('sampleLock');
    const clear = this.route.snapshot.queryParamMap.get('clearSample');
    if (lock === '1' || clear === '1') {
      this.showClearPrompt.set(true);
      void this.router.navigate([], { queryParams: {}, replaceUrl: true });
    }

    this.restoreCache();

    // Every call below is independent; firing them together means Home waits for the
    // slowest one instead of the sum (each is a full round trip to the database).
    this.auth.loadMe().subscribe({
      next: (user) => {
        this.user.set(user);
        this.saveCache();
      },
      error: () => {
        this.error.set('Session expired. Please sign in again.');
        this.loading.set(false);
        this.auth.logout();
      },
    });
    this.ledger.getSettings().subscribe({
      next: (s) => {
        this.hideBalances.set(s.hide_balances);
        this.saveCache();
      },
      error: () => undefined,
    });
    this.reload();
  }

  reload(): void {
    if (!this.onboarding() || !this.summary()) this.loading.set(true);
    let ob: OnboardingStatus | null = null;
    let summary: HomeSummary | null | undefined;
    const settle = () => {
      if (!ob) return;
      if (ob.is_empty) {
        this.summary.set(null);
        this.budgets.set([]);
        this.savings.set([]);
        this.loading.set(false);
      } else if (summary !== undefined) {
        this.loading.set(false);
      }
      this.saveCache();
    };

    this.ledger.getHomeSummary().subscribe({
      next: (s) => {
        summary = s;
        this.summary.set(s);
        settle();
      },
      error: () => {
        summary = null;
        if (ob && !ob.is_empty) this.error.set('Could not load ledger summary.');
        settle();
      },
    });
    this.ledger.listBudgets().subscribe({
      next: (b) => {
        this.budgets.set(b);
        this.saveCache();
      },
    });
    this.ledger.listSavings().subscribe({
      next: (s) => {
        this.savings.set(s);
        this.saveCache();
      },
    });
    this.ledger
      .getAiNudges()
      .pipe(catchError(() => of([] as NudgePublic[])))
      .subscribe((n) => this.nudges.set(n));

    this.ledger.getOnboardingStatus().subscribe({
      next: (status) => {
        ob = status;
        this.onboarding.set(status);
        settle();
        if (status.is_empty) return;
        // Don't block the dashboard on recurring catch-up (can be slow on Neon).
        if (!status.sample_data_active) {
          this.ledger.runDueRecurring().subscribe({
            next: (res) => {
              if (res.created > 0) {
                this.ledger.getHomeSummary().subscribe({
                  next: (summary) => this.summary.set(summary),
                  error: () => undefined,
                });
              }
            },
            error: () => undefined,
          });
        }
      },
      error: () => {
        this.error.set('Could not load onboarding status.');
        this.loading.set(false);
      },
    });
  }

  private cacheKey(): string | null {
    const uid = this.auth.getUserId();
    return uid ? `${HOME_CACHE_PREFIX}${uid}` : null;
  }

  private restoreCache(): void {
    const key = this.cacheKey();
    if (!key) return;
    try {
      const raw = sessionStorage.getItem(key);
      if (!raw) return;
      const c = JSON.parse(raw) as HomeCache;
      this.user.set(c.user);
      this.onboarding.set(c.onboarding);
      this.summary.set(c.summary);
      this.budgets.set(c.budgets ?? []);
      this.savings.set(c.savings ?? []);
      this.hideBalances.set(!!c.hideBalances);
      if (c.onboarding) this.loading.set(false);
    } catch {
      sessionStorage.removeItem(key);
    }
  }

  private saveCache(): void {
    const key = this.cacheKey();
    if (!key || !this.onboarding()) return;
    const c: HomeCache = {
      user: this.user(),
      onboarding: this.onboarding(),
      summary: this.summary(),
      budgets: this.budgets(),
      savings: this.savings(),
      hideBalances: this.hideBalances(),
    };
    try {
      sessionStorage.setItem(key, JSON.stringify(c));
    } catch {
      // storage full or disabled: Home still works, just without instant reloads
    }
  }

  nextTutorial(): void {
    if (this.tutorialStep() < this.tutorialSteps.length - 1) {
      this.tutorialStep.update((s) => s + 1);
      return;
    }
    this.finishTutorial();
  }

  finishTutorial(): void {
    this.busy.set(true);
    this.ledger.completeTutorial().subscribe({
      next: (ob) => {
        this.onboarding.set(ob);
        this.busy.set(false);
        this.saveCache();
      },
      error: () => {
        this.busy.set(false);
        this.error.set('Could not save tutorial progress.');
      },
    });
  }

  populateSample(): void {
    this.busy.set(true);
    this.error.set(null);
    this.ledger.populateSampleData('PK').subscribe({
      next: (ob) => {
        this.onboarding.set(ob);
        this.busy.set(false);
        this.reload();
      },
      error: (err) => {
        this.busy.set(false);
        this.error.set(apiErrorMessage(err, 'Could not populate sample data.'));
      },
    });
  }

  async askClearSample(): Promise<void> {
    const ok = await this.confirm.ask({
      header: 'Clear sample data?',
      message: 'The demo accounts, transactions and friends are removed so you can start logging your own.',
      confirmText: 'Clear',
      destructive: true,
    });
    if (ok) this.clearSample();
  }

  clearSample(): void {
    this.busy.set(true);
    this.ledger.clearSampleData().subscribe({
      next: (ob) => {
        this.onboarding.set(ob);
        this.showClearPrompt.set(false);
        this.busy.set(false);
        this.reload();
      },
      error: () => {
        this.busy.set(false);
        this.error.set('Could not clear sample data.');
      },
    });
  }

  dismissClearPrompt(): void {
    this.showClearPrompt.set(false);
  }

  requestAlteration(path: string): void {
    void this.router.navigateByUrl(path);
  }

  reload(): void {
    this.loading.set(true);
    this.ledger.getOnboardingStatus().subscribe({
      next: (ob) => {
        this.onboarding.set(ob);
        if (ob.is_empty) {
          this.summary.set(null);
          this.budgets.set([]);
          this.savings.set([]);
          this.loading.set(false);
          return;
        }
        const loadDashboard = () => {
          this.ledger.getHomeSummary().subscribe({
            next: (summary) => {
              this.summary.set(summary);
              this.loading.set(false);
            },
            error: () => {
              this.error.set('Could not load ledger summary.');
              this.loading.set(false);
            },
          });
          this.ledger.listBudgets().subscribe({ next: (b) => this.budgets.set(b) });
          this.ledger.listSavings().subscribe({ next: (s) => this.savings.set(s) });
        };
        // Don't block the dashboard on recurring catch-up (can be slow on Neon).
        loadDashboard();
        if (!ob.sample_data_active) {
          this.ledger.runDueRecurring().subscribe({
            next: (res) => {
              if (res.created > 0) {
                this.ledger.getHomeSummary().subscribe({
                  next: (summary) => this.summary.set(summary),
                  error: () => undefined,
                });
              }
            },
            error: () => undefined,
          });
        }
      },
      error: () => {
        this.error.set('Could not load onboarding status.');
        this.loading.set(false);
      },
    });
  }

  nextTutorial(): void {
    if (this.tutorialStep() < this.tutorialSteps.length - 1) {
      this.tutorialStep.update((s) => s + 1);
      return;
    }
    this.finishTutorial();
  }

  finishTutorial(): void {
    this.busy.set(true);
    this.ledger.completeTutorial().subscribe({
      next: (ob) => {
        this.onboarding.set(ob);
        this.busy.set(false);
      },
      error: () => {
        this.busy.set(false);
        this.error.set('Could not save tutorial progress.');
      },
    });
  }

  populateSample(): void {
    this.busy.set(true);
    this.error.set(null);
    this.ledger.populateSampleData('PK').subscribe({
      next: (ob) => {
        this.onboarding.set(ob);
        this.busy.set(false);
        this.reload();
      },
      error: (err) => {
        this.busy.set(false);
        this.error.set(err?.error?.detail ?? 'Could not populate sample data.');
      },
    });
  }

  clearSample(): void {
    this.busy.set(true);
    this.ledger.clearSampleData().subscribe({
      next: (ob) => {
        this.onboarding.set(ob);
        this.showClearPrompt.set(false);
        this.busy.set(false);
        this.reload();
      },
      error: () => {
        this.busy.set(false);
        this.error.set('Could not clear sample data.');
      },
    });
  }

  dismissClearPrompt(): void {
    this.showClearPrompt.set(false);
  }

  requestAlteration(path: string): void {
    if (this.onboarding()?.sample_data_active) {
      this.showClearPrompt.set(true);
      return;
    }
    void this.router.navigateByUrl(path);
  }

  toggleHide(): void {
    const next = !this.hideBalances();
    this.hideBalances.set(next);
    this.ledger.updateSettings({ hide_balances: next }).subscribe({
      error: () => undefined,
    });
  }

  dismissNudge(id: string): void {
    const next = [...this.dismissedNudges(), id].slice(-50);
    this.dismissedNudges.set(next);
    try {
      sessionStorage.setItem('eq.dismissedNudges', JSON.stringify(next));
    } catch {
      /* storage unavailable */
    }
  }

  nudgeIcon(kind: string): string {
    switch (kind) {
      case 'budget':
        return 'savings';
      case 'recurring':
        return 'event_repeat';
      case 'iou':
        return 'handshake';
      case 'pace':
        return 'trending_up';
      case 'friend':
        return 'person_add';
      default:
        return 'auto_awesome';
    }
  }

  private readDismissed(): string[] {
    try {
      const raw = sessionStorage.getItem('eq.dismissedNudges');
      const parsed: unknown = raw ? JSON.parse(raw) : [];
      return Array.isArray(parsed) ? parsed.filter((v): v is string => typeof v === 'string') : [];
    } catch {
      return [];
    }
  }

  amountNumber(value: string | number): number {
    return typeof value === 'number' ? value : Number(value);
  }

  signedAmount(txnType: string, amount: string | number): number {
    const n = this.amountNumber(amount);
    return txnType === 'income' ? Math.abs(n) : -Math.abs(n);
  }

  masked(amount: string | number, currency = 'PKR'): string {
    if (this.hideBalances()) return '••••••';
    return new Intl.NumberFormat('en-PK', {
      style: 'currency',
      currency,
      currencyDisplay: 'narrowSymbol',
      maximumFractionDigits: 0,
    }).format(this.amountNumber(amount));
  }

  accountIcon(type: string): string {
    switch (type) {
      case 'bank':
        return 'account_balance';
      case 'wallet':
        return 'account_balance_wallet';
      case 'credit':
        return 'credit_card';
      default:
        return 'payments';
    }
  }

  txnIcon(txnType: string, category?: string | null): string {
    if (txnType === 'income') return 'south_west';
    if (txnType === 'transfer') return 'swap_horiz';
    const c = (category || '').toLowerCase();
    if (c.includes('food')) return 'restaurant';
    if (c.includes('transport')) return 'directions_bus';
    if (c.includes('bill')) return 'bolt';
    if (c.includes('shop')) return 'shopping_bag';
    return 'receipt_long';
  }
}
