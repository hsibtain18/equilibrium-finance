import { DatePipe, TitleCasePipe } from '@angular/common';
import { ConfirmService } from '../../../shared/confirm/confirm.service';
import { Component, ElementRef, OnInit, computed, effect, inject, signal, viewChild } from '@angular/core';
import { FormBuilder, ReactiveFormsModule } from '@angular/forms';
import { RouterLink, RouterOutlet } from '@angular/router';

import { AccountPublic, CategoryPublic, TransactionPublic } from '../../../core/api/ledger.models';
import { apiErrorMessage } from '../../../core/api/api-status.service';
import { AvatarStackComponent } from '../../../shared/avatar/avatar-stack.component';
import { LedgerService, TxnSearchParams } from '../../../core/api/ledger.service';
import { OfflineSyncService } from '../../../core/offline/offline-sync.service';
import { LocalOfflineDraft } from '../../../core/offline/offline-db';
import { CurrencyService } from '../../../core/currency/currency.service';
import { TransactionActionsService } from '../../../shared/transactions/transaction-actions.service';
import { ToastService } from '../../../shared/toast/toast.service';
import { DestroyRef } from '@angular/core';
import { takeUntilDestroyed } from '@angular/core/rxjs-interop';
import { Subscription, catchError, forkJoin, of } from 'rxjs';
import { SkeletonComponent } from '../../../shared/skeleton/skeleton.component';
import { EmptyStateComponent } from '../../../shared/empty-state/empty-state.component';
import { MoneyPipe } from '../../../shared/money/money.pipe';
import { saveTextFile } from '../../../shared/files/save-file';
import { OfflineDataService } from '../../../core/offline/offline-data.service';
import { filterRows } from './filter-rows';
import { MoneyInputDirective } from '../../../shared/money/money-input.directive';
import { dateLocale, t } from '../../../core/i18n/t';
import { FromServerPipe, TPipe } from '../../../core/i18n/t.pipe';

const PAGE = 100;
/** The most the server returns at once. */
const MAX_PAGE = 200;

type TypeFilter = '' | 'expense' | 'income' | 'transfer';

interface DayGroup {
  key: string;
  label: string;
  rows: TransactionPublic[];
}

const CATEGORY_ICONS: [RegExp, string][] = [
  [/food|dining|restaurant|cafe|coffee/i, 'restaurant'],
  [/grocer|mart|super/i, 'shopping_cart'],
  [/transport|commute|ride|careem|uber|rickshaw/i, 'directions_car'],
  [/fuel|petrol/i, 'local_gas_station'],
  [/util|electric|bill|gas|water|internet/i, 'bolt'],
  [/rent|home|house/i, 'home'],
  [/health|medic|pharma/i, 'medical_services'],
  [/shop|cloth/i, 'shopping_bag'],
  [/salary|payroll|income/i, 'account_balance'],
  [/travel|trip/i, 'luggage'],
];

@Component({
  selector: 'app-transactions-list',
  standalone: true,
  imports: [TPipe, FromServerPipe, AvatarStackComponent, DatePipe, MoneyInputDirective, MoneyPipe, EmptyStateComponent, SkeletonComponent, ReactiveFormsModule, RouterLink, RouterOutlet, TitleCasePipe],
  templateUrl: './transactions-list.component.html',
  styleUrl: './transactions-list.component.scss',
})
export class TransactionsListComponent implements OnInit {
  protected readonly cur = inject(CurrencyService);
  private readonly fb = inject(FormBuilder);
  private readonly ledger = inject(LedgerService);
  private readonly confirm = inject(ConfirmService);
  private readonly offline = inject(OfflineSyncService);
  private readonly offlineData = inject(OfflineDataService);
  private readonly actions = inject(TransactionActionsService);
  private readonly toast = inject(ToastService);
  private readonly destroyRef = inject(DestroyRef);

  /** Select mode: tick rows, then delete, recategorise or tag them together. */
  readonly selecting = signal(false);
  /** True while a transaction is open in the slide-over panel. */
  readonly detailOpen = signal(false);
  readonly selected = signal<Set<string>>(new Set());
  readonly bulkBusy = signal(false);
  readonly selectedCount = computed(() => this.selected().size);

  readonly rows = signal<TransactionPublic[]>([]);
  readonly accounts = signal<AccountPublic[]>([]);
  readonly categories = signal<CategoryPublic[]>([]);
  readonly edits = signal<{ id: string; summary: string; at: string }[]>([]);
  readonly error = signal<string | null>(null);
  readonly loading = signal(true);
  readonly showFilters = signal(false);
  readonly waiting = signal<{ id: string; label: string; amount: number; people: number; failed: string | null }[]>([]);
  readonly syncing = signal(false);

  readonly typeChips: { value: TypeFilter; label: string }[] = [
    { value: '', label: t('All') },
    { value: 'expense', label: t('Expenses') },
    { value: 'income', label: t('Income') },
    { value: 'transfer', label: t('Transfers') },
  ];

  readonly filters = this.fb.nonNullable.group({
    q: [''],
    txn_type: ['' as TypeFilter],
    account_id: [''],
    category_id: [''],
    tag: [''],
    date_from: [''],
    date_to: [''],
    min_amount: [null as number | null],
    max_amount: [null as number | null],
  });

  private searchTimer?: ReturnType<typeof setTimeout>;
  /** Set while the rows come from the month log saved on this phone. */
  readonly savedAt = signal<string | null>(null);

  /** Search as you type, once typing pauses. */
  onQueryInput(): void {
    clearTimeout(this.searchTimer);
    this.searchTimer = setTimeout(() => this.search(), 350);
  }

  /** Quick date ranges for the filter panel. */
  setRange(kind: 'month' | '30d' | 'year' | 'all'): void {
    const now = new Date();
    const iso = (d: Date) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;
    let from = '';
    if (kind === 'month') from = iso(new Date(now.getFullYear(), now.getMonth(), 1));
    if (kind === '30d') from = iso(new Date(now.getTime() - 29 * 86_400_000));
    if (kind === 'year') from = iso(new Date(now.getFullYear(), 0, 1));
    this.filters.patchValue({ date_from: from, date_to: '' });
    this.search();
  }

  /** Totals over every match; null while offline or when the server can't give them. */
  readonly totals = signal<{ count: number; net: number } | null>(null);
  readonly hasMore = signal(false);
  readonly loadingMore = signal(false);
  private request?: Subscription;
  private readonly moreButton = viewChild<ElementRef<HTMLElement>>('more');

  constructor() {
    // Load older entries shortly before the end of the list scrolls into view. Re-armed after each
    // page; a failed page leaves the rows alone, so the button is there to try again.
    effect((onCleanup) => {
      const button = this.moreButton()?.nativeElement;
      this.rows();
      if (!button) return;
      const observer = new IntersectionObserver(
        (seen) => {
          if (seen.some((s) => s.isIntersecting)) this.loadMore();
        },
        { rootMargin: '600px' },
      );
      observer.observe(button);
      onCleanup(() => observer.disconnect());
    });
  }

  readonly count = computed(() => this.totals()?.count ?? this.rows().length);

  readonly netFlow = computed(() =>
    this.totals()?.net ?? this.rows().reduce((sum, r) => {
      const amt = Number(r.amount) || 0;
      if (r.txn_type === 'income') return sum + amt;
      if (r.txn_type === 'expense') return sum - amt;
      return sum;
    }, 0),
  );

  readonly currency = computed(() => this.rows()[0]?.currency_code ?? this.cur.code());

  readonly groups = computed<DayGroup[]>(() => {
    const map = new Map<string, TransactionPublic[]>();
    for (const r of this.rows()) {
      const key = r.occurred_on;
      const list = map.get(key);
      if (list) list.push(r);
      else map.set(key, [r]);
    }
    return [...map.entries()].map(([key, rows]) => ({ key, label: this.dayLabel(key), rows }));
  });

  ngOnInit(): void {
    this.ledger.changed.pipe(takeUntilDestroyed(this.destroyRef)).subscribe(() => {
      this.search(true);
      this.loadWaiting();
    });
    this.ledger.listAccounts().subscribe((a) => this.accounts.set(a));
    this.ledger.listCategories().subscribe((c) => this.categories.set(c));
    this.search();
    this.loadWaiting();
  }

  /** Expenses saved on this phone that haven't reached the server yet. */
  loadWaiting(): void {
    this.offline.listLocal().subscribe({
      next: (drafts) => this.waiting.set(drafts.map((d) => this.describeDraft(d))),
      error: () => this.waiting.set([]),
    });
  }

  syncNow(): void {
    if (this.syncing()) return;
    this.syncing.set(true);
    this.offline.syncNow().subscribe({
      next: () => {
        this.syncing.set(false);
        this.loadWaiting();
        this.search();
      },
      error: () => this.syncing.set(false),
    });
  }

  private describeDraft(d: LocalOfflineDraft): { id: string; label: string; amount: number; people: number; failed: string | null } {
    let body: Record<string, unknown> = {};
    let kind = '';
    try {
      const data = JSON.parse(d.payload_json) as Record<string, unknown>;
      kind = String(data['kind']);
      body = (data['payload'] ?? data) as Record<string, unknown>;
    } catch {
      /* keep the empty body: the row still shows as waiting */
    }
    const splits = (body['splits'] as unknown[] | undefined) ?? [];
    const fallback = kind === 'transfer' ? t('Transfer') : body['txn_type'] === 'income' ? t('Income') : t('Expense');
    return {
      id: d.id,
      label: String(body['merchant'] || body['note'] || fallback),
      amount: Number(body['amount'] ?? 0),
      people: Math.max(splits.length - 1, 0),
      failed: d.status === 'failed' ? (d.last_error ?? t('Could not sync')) : null,
    };
  }

  activeFilterCount(): number {
    const v = this.filters.getRawValue();
    return [v.account_id, v.category_id, v.tag, v.date_from, v.date_to, v.min_amount, v.max_amount].filter(Boolean).length;
  }

  setType(value: TypeFilter): void {
    this.filters.patchValue({ txn_type: value });
    this.search();
  }

  clearQuery(): void {
    this.filters.patchValue({ q: '' });
    this.search();
  }

  toggleSelecting(): void {
    this.selecting.update((v) => !v);
    this.selected.set(new Set());
  }

  toggleRow(id: string): void {
    this.selected.update((set) => {
      const next = new Set(set);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      return next;
    });
  }

  onRowClick(ev: Event, id: string): void {
    if (!this.selecting()) return;
    ev.preventDefault();
    this.toggleRow(id);
  }

  selectAllShown(): void {
    this.selected.set(new Set(this.rows().map((r) => r.id)));
  }

  private selectedRows(): TransactionPublic[] {
    const ids = this.selected();
    return this.rows().filter((r) => ids.has(r.id));
  }

  async bulkDelete(): Promise<void> {
    const rows = this.selectedRows();
    if (!rows.length || this.bulkBusy()) return;
    this.bulkBusy.set(true);
    this.actions.remove(rows).subscribe(() => {
      this.bulkBusy.set(false);
      this.selected.set(new Set());
      this.selecting.set(false);
    });
  }

  async bulkCategory(categoryId: string): Promise<void> {
    const rows = this.selectedRows().filter((r) => r.txn_type !== 'transfer');
    if (!categoryId || !rows.length || this.bulkBusy()) return;
    this.bulkBusy.set(true);
    forkJoin(rows.map((r) => this.ledger.updateTransaction(r.id, { category_id: categoryId }))).subscribe({
      next: () => {
        this.bulkBusy.set(false);
        this.toast.show(t('Category set on {0} {1}', rows.length, rows.length === 1 ? 'transaction' : 'transactions'));
        this.selected.set(new Set());
        this.selecting.set(false);
        this.search(true);
      },
      error: () => {
        this.bulkBusy.set(false);
        this.toast.error(t('Could not update every transaction.'));
      },
    });
  }

  async bulkTag(): Promise<void> {
    const rows = this.selectedRows();
    if (!rows.length || this.bulkBusy()) return;
    const tag = await this.confirm.askText({ header: t('Add a tag'), message: t('To {0} selected', rows.length), placeholder: 'trip' });
    const clean = (tag ?? '').trim().replace(/^#/, '');
    if (!clean) return;
    this.bulkBusy.set(true);
    forkJoin(
      rows.map((r) => {
        const existing = (r.tags ?? '').split(',').map((t) => t.trim()).filter(Boolean);
        const merged = existing.includes(clean) ? existing : [...existing, clean];
        return this.ledger.updateTransaction(r.id, { tags: merged.join(',') });
      }),
    ).subscribe({
      next: () => {
        this.bulkBusy.set(false);
        this.toast.show(t('Tagged {0} {1} #{2}', rows.length, rows.length === 1 ? 'transaction' : 'transactions', clean));
        this.selected.set(new Set());
        this.selecting.set(false);
        this.search(true);
      },
      error: () => {
        this.bulkBusy.set(false);
        this.toast.error(t('Could not tag every transaction.'));
      },
    });
  }

  hasFilters(): boolean {
    const v = this.filters.getRawValue();
    return !!(v.q || v.txn_type || v.account_id || v.category_id || v.tag || v.date_from || v.date_to || v.min_amount || v.max_amount);
  }

  clearAll(): void {
    this.filters.reset({ q: '', txn_type: '', account_id: '', category_id: '', tag: '', date_from: '', date_to: '', min_amount: null, max_amount: null });
    this.search();
  }

  resetFilters(): void {
    this.filters.patchValue({ account_id: '', category_id: '', tag: '', date_from: '', date_to: '', min_amount: null, max_amount: null });
    this.search();
  }

  private searchParams(): TxnSearchParams {
    const value = this.filters.getRawValue();
    return {
      q: value.q || undefined,
      txn_type: value.txn_type || undefined,
      account_id: value.account_id || undefined,
      category_id: value.category_id || undefined,
      tag: value.tag || undefined,
      date_from: value.date_from || undefined,
      date_to: value.date_to || undefined,
      min_amount: value.min_amount || undefined,
      max_amount: value.max_amount || undefined,
    };
  }

  loadMore(): void {
    if (this.loadingMore() || this.loading()) return;
    this.loadingMore.set(true);
    this.error.set(null);
    this.request = this.ledger
      .listTransactions({ ...this.searchParams(), limit: PAGE, offset: this.rows().length })
      .subscribe({
        next: (more) => {
          // An entry added meanwhile shifts the pages, so drop rows already shown.
          const shown = new Set(this.rows().map((r) => r.id));
          this.rows.update((rows) => [...rows, ...more.filter((r) => !shown.has(r.id))]);
          this.hasMore.set(more.length === PAGE);
          this.loadingMore.set(false);
        },
        error: (err) => {
          this.loadingMore.set(false);
          this.error.set(apiErrorMessage(err, t('Could not load more transactions.')));
        },
      });
  }

  /** `keepLength` reloads as many rows as are on screen, so a small edit doesn't shorten the list. */
  search(keepLength = false): void {
    this.request?.unsubscribe(); // a slow earlier answer must not replace this one
    this.loadingMore.set(false);
    this.loading.set(true);
    this.error.set(null);
    if (!navigator.onLine && this.showSaved()) return;
    const params = this.searchParams();
    const limit = keepLength ? Math.min(MAX_PAGE, Math.max(PAGE, this.rows().length)) : PAGE;
    this.request = forkJoin({
      rows: this.ledger.listTransactions({ ...params, limit }),
      totals: this.ledger.transactionTotals(params).pipe(catchError(() => of(null))),
    }).subscribe({
      next: ({ rows, totals }) => {
        this.rows.set(rows);
        this.totals.set(totals && { count: totals.count, net: Number(totals.net) });
        this.hasMore.set(rows.length === limit);
        this.savedAt.set(null);
        this.loading.set(false);
      },
      error: (err) => {
        if ((err?.status === 0 || err?.status >= 500) && this.showSaved()) return;
        this.savedAt.set(null);
        this.rows.set([]);
        this.totals.set(null);
        this.hasMore.set(false);
        this.loading.set(false);
        this.error.set(apiErrorMessage(err, t('Could not load transactions.')));
      },
    });
  }

  private showSaved(): boolean {
    const log = this.offlineData.monthLog();
    if (!log) return false;
    this.totals.set(null);
    this.hasMore.set(false);
    this.rows.set(filterRows(log.rows, this.filters.getRawValue()));
    this.savedAt.set(log.savedAt);
    this.selecting.set(false);
    this.loading.set(false);
    return true;
  }

  async removeWaiting(id: string): Promise<void> {
    const ok = await this.confirm.ask({
      header: t('Delete this unsent entry?'),
      message: t('It has not reached the server, so it cannot be recovered.'),
      confirmText: t('Delete'),
      destructive: true,
    });
    if (ok) this.offline.remove(id).subscribe(() => this.loadWaiting());
  }

  exportCsv(): void {
    this.ledger.exportCsv().subscribe({
      next: (blob) => {
        saveTextFile(blob, 'transactions.csv').catch(() => this.error.set(t('Could not export your transactions.')));
      },
      error: (err) => this.error.set(apiErrorMessage(err, t('Could not export your transactions.'))),
    });
  }

  showEdits(id: string): void {
    this.ledger.listEdits(id).subscribe({
      next: (items) =>
        this.edits.set(
          items.map((e) => ({ id: e.id, summary: e.change_summary, at: e.created_at })),
        ),
    });
  }

  hashtags(tags: string): string {
    return tags
      .split(',')
      .map((t) => t.trim())
      .filter(Boolean)
      .map((t) => `#${t}`)
      .join(' ');
  }

  async quickTag(id: string, tags: string | null | undefined): Promise<void> {
    const next = await this.confirm.askText({
      header: t('Tags'),
      message: t('Separate tags with commas'),
      value: tags ?? '',
      placeholder: t('trip, office'),
    });
    if (next === null) return;
    this.ledger.updateTransaction(id, { tags: next }).subscribe({
      next: () => this.search(true),
      error: (err) => this.error.set(apiErrorMessage(err, t('Could not save the tags.'))),
    });
  }

  signed(row: TransactionPublic): number {
    const amt = Number(row.amount) || 0;
    return row.txn_type === 'income' ? amt : -amt;
  }

  iconFor(row: TransactionPublic): string {
    if (row.txn_type === 'transfer') return 'swap_horiz';
    if (row.txn_type === 'income') return 'south_west';
    const hay = `${row.category_name ?? ''} ${row.merchant ?? ''}`;
    return CATEGORY_ICONS.find(([re]) => re.test(hay))?.[1] ?? 'receipt_long';
  }

  private dayLabel(iso: string): string {
    const d = new Date(`${iso}T00:00:00`);
    if (Number.isNaN(d.getTime())) return iso;
    const today = new Date();
    today.setHours(0, 0, 0, 0);
    const diff = Math.round((today.getTime() - d.getTime()) / 86_400_000);
    if (diff === 0) return t('Today');
    if (diff === 1) return t('Yesterday');
    return d.toLocaleDateString(dateLocale('en-GB'), { day: 'numeric', month: 'short', year: 'numeric' });
  }
}
