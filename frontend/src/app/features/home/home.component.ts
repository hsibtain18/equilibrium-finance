import { DatePipe, DecimalPipe, TitleCasePipe } from '@angular/common';
import { Component, DestroyRef, OnInit, computed, inject, signal } from '@angular/core';
import { takeUntilDestroyed } from '@angular/core/rxjs-interop';
import { ActivatedRoute, Router, RouterLink } from '@angular/router';

import { catchError, of } from 'rxjs';

import { AiAvailabilityService } from '../../core/api/ai-availability.service';
import { BudgetPublic, FriendRecordedDebt, HomeSummary, IouPublic, NudgePublic, OnboardingStatus, SavingsPublic } from '../../core/api/ledger.models';
import { AvatarStackComponent } from '../../shared/avatar/avatar-stack.component';
import { HOME_CACHE_PREFIX, LedgerService } from '../../core/api/ledger.service';
import { AuthService } from '../../core/auth/auth.service';
import { UserPublic } from '../../core/auth/auth.models';
import { ThemeService } from '../../core/theme/theme.service';
import { ConfirmService } from '../../shared/confirm/confirm.service';
import { apiErrorMessage } from '../../core/api/api-status.service';
import { CurrencyService } from '../../core/currency/currency.service';
import { SkeletonComponent } from '../../shared/skeleton/skeleton.component';
import { formatMoney } from '../../shared/money/money-format';
import { OfflineSyncService } from '../../core/offline/offline-sync.service';
import { MoneyPipe } from '../../shared/money/money.pipe';
import { dateLocale, t } from '../../core/i18n/t';
import { FromServerPipe, TPipe } from '../../core/i18n/t.pipe';

interface HomeCache {
  user: UserPublic | null;
  onboarding: OnboardingStatus | null;
  summary: HomeSummary | null;
  budgets: BudgetPublic[];
  savings: SavingsPublic[];
  hideBalances: boolean;
}

/** Local flavour for the welcome copy and sample-data blurb, per profile country. */
const FLAVOUR: Record<string, { place: string; city: string; banks: string; trip: string; sample: string }> = {
  PK: { place: t('Pakistan'), city: 'Karachi', banks: 'HBL, JazzCash', trip: 'Murree-style', sample: 'HBL, JazzCash, Imtiaz, Murree trip' },
  AE: { place: t('the UAE'), city: 'Dubai', banks: 'Emirates NBD, Careem Pay', trip: 'Hatta-style', sample: 'Emirates NBD, Careem Pay, Spinneys, Hatta weekend' },
  US: { place: t('the US'), city: 'New York', banks: 'Chase, Venmo', trip: 'Lake Tahoe-style', sample: 'Chase, Venmo, Costco, Lake Tahoe trip' },
};

function tutorialStepsFor(country: string, currency: string) {
  const f = FLAVOUR[country] ?? FLAVOUR['PK'];
  return [
    {
      title: t('Welcome to USplit'),
      body: t('Track personal spending, shared trips, and IOUs in one {0} ledger, set up for {1}.', currency, f.place),
    },
    {
      title: t('Accounts & expenses'),
      body: t('Add {0}, cash, or credit — then log expenses, income, and transfers between your own accounts.', f.banks),
    },
    {
      title: t('Friends, trips & budgets'),
      body: t('Split with friends, settle IOUs, run a {0} trip ledger, and keep monthly budgets on track.', f.trip),
    },
    {
      title: t('Try sample data'),
      body: t('Start empty, or populate {0} sample data to explore. Clear it anytime before you keep real transactions.', f.place),
    },
  ];
}

@Component({
  selector: 'app-home',
  standalone: true,
  imports: [TPipe, FromServerPipe, AvatarStackComponent, MoneyPipe, DatePipe, DecimalPipe, RouterLink, SkeletonComponent, TitleCasePipe],
  templateUrl: './home.component.html',
  styleUrl: './home.component.scss',
})
export class HomeComponent implements OnInit {
  readonly Math = Math;
  private readonly auth = inject(AuthService);
  private readonly ledger = inject(LedgerService);
  readonly offline = inject(OfflineSyncService);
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
  readonly ious = signal<IouPublic[]>([]);
  readonly friendDebts = signal<FriendRecordedDebt[]>([]);
  readonly onboarding = signal<OnboardingStatus | null>(null);
  readonly loading = signal(true);
  readonly busy = signal(false);
  readonly clearing = signal(false);
  readonly error = signal<string | null>(null);
  readonly hideBalances = signal(false);
  readonly tutorialStep = signal(0);
  private started = false;
  readonly showClearPrompt = signal(false);

  protected readonly cur = inject(CurrencyService);

  get tutorialSteps() {
    return tutorialStepsFor(this.user()?.country_code ?? 'PK', this.cur.code());
  }

  /** Blurb for the empty-ledger card and the sample banner. */
  get sampleBlurb(): { place: string; sample: string } {
    const f = FLAVOUR[this.user()?.country_code ?? 'PK'] ?? FLAVOUR['PK'];
    return { place: f.place, sample: f.sample };
  }

  readonly nudges = signal<NudgePublic[]>([]);
  private readonly dismissedNudges = signal<string[]>(this.readDismissed());
  readonly visibleNudges = computed(() => {
    const dismissed = new Set(this.dismissedNudges());
    return this.nudges().filter((n) => !dismissed.has(n.id)).slice(0, 3);
  });

  readonly greeting = computed(() => {
    const hour = new Date().getHours();
    if (hour < 12) return t('Good morning');
    if (hour < 17) return t('Good afternoon');
    return t('Good evening');
  });

  readonly firstName = computed(() => {
    const name = this.user()?.full_name?.trim() || this.user()?.email || 'there';
    return name.split(/\s+/)[0];
  });

  readonly dateLine = computed(() => {
    const d = new Date();
    return d.toLocaleDateString(dateLocale(this.cur.info().locale), {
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
    const left = limit - spent; // below zero when over budget
    const pct = limit ? (spent / limit) * 100 : 0;
    return { spent, limit, left, pct };
  });

  /** Money friends owe you and money you owe, from open IOUs and what friends recorded. */
  readonly owed = computed(() => this.sumIous('they_owe'));
  readonly owing = computed(
    () => this.sumIous('i_owe') + this.friendDebts().reduce((sum, d) => sum + Number(d.amount), 0),
  );
  readonly hasIous = computed(
    () => this.friendDebts().length > 0 || this.ious().some((i) => i.status === 'open'),
  );

  /** Is month-to-date spending ahead of the calendar? Drives the pill on the hero card. */
  readonly pace = computed<{ label: string; tone: 'safe' | 'warn' | 'bad' } | null>(() => {
    const b = this.budgetRollup();
    if (!b || !b.limit) return null;
    const now = new Date();
    const days = new Date(now.getFullYear(), now.getMonth() + 1, 0).getDate();
    const elapsedPct = (now.getDate() / days) * 100;
    if (b.spent > b.limit) return { label: t('Over budget'), tone: 'bad' };
    if (b.pct > elapsedPct + 8) return { label: t('Spending fast'), tone: 'warn' };
    return { label: t('Safe pace'), tone: 'safe' };
  });

  get country(): { code: string; city: string } {
    const code = this.user()?.country_code ?? 'PK';
    return { code, city: (FLAVOUR[code] ?? FLAVOUR['PK']).city };
  }

  private sumIous(direction: string): number {
    return this.ious()
      .filter((i) => i.direction === direction && i.status === 'open')
      .reduce((sum, i) => sum + Number(i.remaining_amount), 0);
  }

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
    this.ledger.sampleCleared.pipe(takeUntilDestroyed(this.destroyRef)).subscribe((status) => this.dropSampleData(status));
    const lock = this.route.snapshot.queryParamMap.get('sampleLock');
    const clear = this.route.snapshot.queryParamMap.get('clearSample');
    if (lock === '1' || clear === '1') {
      this.showClearPrompt.set(true);
      void this.router.navigate([], { queryParams: {}, replaceUrl: true });
    }

    this.restoreCache();
    // Keeps the greeting by name while there is no saved copy to show.
    if (!this.user()) this.user.set(this.auth.currentUser());

    // Every call below is independent; firing them together means Home waits for the
    // slowest one instead of the sum (each is a full round trip to the database).
    this.loadUser();
    this.ledger.getSettings().subscribe({
      next: (s) => {
        this.hideBalances.set(s.hide_balances);
        this.saveCache();
      },
      error: () => undefined,
    });
    this.reload();
  }

  /** A rejected session is signed out by the auth interceptor; any other failure keeps the user signed in. */
  private loadUser(): void {
    this.auth.loadMe().subscribe({
      next: (user) => {
        this.user.set(user);
        this.saveCache();
      },
      error: () => undefined,
    });
  }

  reload(): void {
    this.error.set(null);
    if (this.started && !this.auth.currentUser()) this.loadUser();
    this.started = true;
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
        if (ob && !ob.is_empty) this.error.set(t('Could not load ledger summary.'));
        settle();
      },
    });
    this.ledger.listBudgets().subscribe({
      next: (b) => {
        this.budgets.set(b);
        this.saveCache();
      },
      error: () => undefined,
    });
    this.ledger.listSavings().subscribe({
      next: (s) => {
        this.savings.set(s);
        this.saveCache();
      },
      error: () => undefined,
    });
    this.ledger
      .listIous()
      .pipe(catchError(() => of([] as IouPublic[])))
      .subscribe((i) => this.ious.set(i));
    this.ledger.listFriendRecordedDebts().subscribe((d) => this.friendDebts.set(d));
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
      error: (err) => {
        this.error.set(apiErrorMessage(err, t('Could not load your ledger.')));
        this.loading.set(false);
      },
    });
  }

  /** Each card reloads on its own, so without this old sample figures sit beside new empty ones. */
  private dropSampleData(status: OnboardingStatus): void {
    this.onboarding.set(status);
    this.showClearPrompt.set(false);
    this.summary.set(null);
    this.budgets.set([]);
    this.savings.set([]);
    this.ious.set([]);
    this.friendDebts.set([]);
    this.nudges.set([]);
    this.saveCache();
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
        this.error.set(t('Could not save tutorial progress.'));
      },
    });
  }

  populateSample(): void {
    this.busy.set(true);
    this.error.set(null);
    this.ledger.populateSampleData().subscribe({
      next: (ob) => {
        this.onboarding.set(ob);
        this.busy.set(false);
        this.reload();
      },
      error: (err) => {
        this.busy.set(false);
        this.error.set(apiErrorMessage(err, t('Could not populate sample data.')));
      },
    });
  }

  async askClearSample(): Promise<void> {
    const ok = await this.confirm.ask({
      header: t('Clear sample data?'),
      message: t('The demo accounts, transactions and friends are removed so you can start logging your own.'),
      confirmText: t('Clear'),
      destructive: true,
    });
    if (ok) this.clearSample();
  }

  clearSample(): void {
    this.busy.set(true);
    this.clearing.set(true);
    this.ledger.clearSampleData().subscribe({
      next: (ob) => {
        this.onboarding.set(ob);
        this.showClearPrompt.set(false);
        this.busy.set(false);
        this.clearing.set(false);
        this.reload();
      },
      error: () => {
        this.busy.set(false);
        this.clearing.set(false);
        this.error.set(t('Could not clear sample data.'));
      },
    });
  }

  dismissClearPrompt(): void {
    this.showClearPrompt.set(false);
  }

  requestAlteration(path: string): void {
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

  masked(amount: string | number, currency = this.cur.code()): string {
    if (this.hideBalances()) return '••••••';
    return formatMoney(this.amountNumber(amount), this.cur.symbolFor(currency));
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
