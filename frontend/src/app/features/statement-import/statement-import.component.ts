import { DatePipe } from '@angular/common';
import { HttpErrorResponse, HttpEventType } from '@angular/common/http';
import { Component, ElementRef, OnDestroy, OnInit, computed, effect, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { RouterLink } from '@angular/router';
import { Subscription } from 'rxjs';

import { apiErrorMessage } from '../../core/api/api-status.service';
import {
  AccountPublic,
  CategoryPublic,
  StatementImportPublic,
  StatementPreview,
  StatementRow,
} from '../../core/api/ledger.models';
import { LedgerService } from '../../core/api/ledger.service';
import { t } from '../../core/i18n/t';
import { TPipe } from '../../core/i18n/t.pipe';
import { ConfirmService } from '../../shared/confirm/confirm.service';
import { MoneyPipe } from '../../shared/money/money.pipe';
import { isSampleLock } from '../../shared/sample-banner/sample-banner.component';
import { ToastService } from '../../shared/toast/toast.service';

type Step = 'upload' | 'read' | 'save';
export type ReviewRow = StatementRow & { id: number; keep: boolean };

const MAX_BYTES = 10_000_000;
const PAGE = 100;
/** A closing balance older than this says little about what is in the account today. */
const RECENT_DAYS = 40;

/** Bank or card statement → checked list → saved in one go. */
@Component({
  selector: 'app-statement-import',
  standalone: true,
  imports: [DatePipe, FormsModule, MoneyPipe, RouterLink, TPipe],
  templateUrl: './statement-import.component.html',
  styleUrl: './statement-import.component.scss',
})
export class StatementImportComponent implements OnInit, OnDestroy {
  private readonly ledger = inject(LedgerService);
  private readonly confirm = inject(ConfirmService);
  private readonly toast = inject(ToastService);

  readonly accounts = signal<AccountPublic[]>([]);
  readonly categories = signal<CategoryPublic[]>([]);
  readonly recent = signal<StatementImportPublic[]>([]);
  readonly loaded = signal(false);

  readonly screen = signal<'pick' | 'working' | 'columns' | 'review' | 'done'>('pick');
  readonly step = signal<Step>('upload');
  readonly percent = signal(0);
  readonly error = signal<string | null>(null);

  readonly accountId = signal('');
  readonly fileName = signal('');
  readonly preview = signal<StatementPreview | null>(null);
  readonly rows = signal<ReviewRow[]>([]);
  readonly shown = signal(PAGE);
  readonly editing = signal<number | null>(null);
  readonly balance = signal<'statement' | 'add' | 'keep'>('keep');
  readonly result = signal<StatementImportPublic | null>(null);
  readonly skipped = signal(0);

  readonly account = computed(() => this.accounts().find((a) => a.id === this.accountId()));
  readonly otherAccounts = computed(() => this.accounts().filter((a) => a.id !== this.accountId()));
  readonly kept = computed(() => this.rows().filter((r) => r.keep));
  readonly moneyIn = computed(() => this.total('in'));
  readonly moneyOut = computed(() => this.total('out'));
  readonly duplicates = computed(() => this.rows().filter((r) => r.duplicate).length);
  readonly unsure = computed(() => this.kept().filter((r) => r.unsure).length);
  readonly missingAccount = computed(() => this.kept().filter((r) => r.is_transfer && !r.other_account_id).length);

  readonly steps: { id: Step; label: string }[] = [
    { id: 'upload', label: t('Uploading') },
    { id: 'read', label: t('Reading') },
    { id: 'save', label: t('Saving') },
  ];

  /** Questions for a file whose columns we couldn't recognise. */
  readonly columnRoles = [
    { id: 'date', label: t('Date') },
    { id: 'description', label: t('Description') },
    { id: 'debit', label: t('Debit (money out)') },
    { id: 'credit', label: t('Credit (money in)') },
    { id: 'amount', label: t('Amount, if debit and credit share one column') },
    { id: 'balance', label: t('Balance') },
  ];
  readonly chosen = signal<Partial<Record<string, number>>>({});
  readonly columnsReady = computed(() => {
    const c = this.chosen();
    return c['date'] !== undefined && (c['amount'] ?? c['debit'] ?? c['credit']) !== undefined;
  });

  private readonly host = inject<ElementRef<HTMLElement>>(ElementRef);
  /** Each stage starts at the top, however far down the list the person was. */
  private readonly toTop = effect(() => {
    this.screen();
    setTimeout(() => this.host.nativeElement.querySelector('header')?.scrollIntoView({ block: 'center' }));
  });

  private file: File | null = null;
  private password = '';
  private dayFirst: boolean | undefined;
  private clientKey = '';
  private request?: Subscription;

  ngOnInit(): void {
    this.ledger.listAccounts().subscribe({
      next: (rows) => {
        this.accounts.set(rows);
        this.loaded.set(true);
        const banks = rows.filter((a) => a.account_type === 'bank' || a.account_type === 'credit');
        if (banks.length === 1) this.accountId.set(banks[0].id);
      },
      error: (err) => {
        this.loaded.set(true);
        this.error.set(apiErrorMessage(err, t('Could not load accounts.')));
      },
    });
    this.loadCategories();
    this.loadRecent();
  }

  ngOnDestroy(): void {
    this.request?.unsubscribe();
  }

  pick(input: HTMLInputElement): void {
    const file = input.files?.[0];
    input.value = ''; // so the same file can be chosen again
    if (!file) return;
    if (file.size > MAX_BYTES) {
      this.error.set(t('This file is too large (max 10 MB).'));
      return;
    }
    this.file = file;
    this.fileName.set(file.name);
    this.password = '';
    this.dayFirst = undefined;
    this.chosen.set({});
    this.read();
  }

  useColumns(): void {
    this.read(this.chosen());
  }

  choose(role: string, value: number | null): void {
    const next = { ...this.chosen() };
    if (value === null) delete next[role];
    else next[role] = value;
    this.chosen.set(next);
  }

  swapDates(): void {
    this.dayFirst = !this.preview()?.day_first;
    this.read(Object.keys(this.chosen()).length ? this.chosen() : undefined);
  }

  private read(columns?: Partial<Record<string, number>>): void {
    if (!this.file) return;
    this.error.set(null);
    this.percent.set(0);
    this.step.set('upload');
    this.screen.set('working');
    this.request?.unsubscribe();
    this.request = this.ledger
      .readStatement(this.file, this.accountId(), {
        password: this.password,
        columns,
        day_first: this.dayFirst,
      })
      .subscribe({
        next: (event) => {
          if (event.type === HttpEventType.UploadProgress) {
            this.percent.set(event.total ? Math.round((event.loaded / event.total) * 100) : 0);
            if (event.total && event.loaded >= event.total) this.step.set('read');
          } else if (event.type === HttpEventType.Response && event.body) {
            this.show(event.body);
          }
        },
        error: (err: HttpErrorResponse) => {
          if (err.status === 423) {
            void this.askPassword(apiErrorMessage(err, ''), columns);
            return;
          }
          this.screen.set('pick');
          if (!isSampleLock(err)) this.error.set(apiErrorMessage(err, t("We couldn't read this file.")));
        },
      });
  }

  private async askPassword(message: string, columns?: Partial<Record<string, number>>): Promise<void> {
    this.screen.set('pick');
    const typed = await this.confirm.askText({
      header: t('This statement is locked'),
      message: `${message} ${t("It's used once to open the file and is never saved.")}`,
      placeholder: t('File password'),
      confirmText: t('Open file'),
      type: 'password',
      attributes: { autocomplete: 'off', autocapitalize: 'off' },
    });
    if (!typed) return;
    this.password = typed;
    this.read(columns);
  }

  private show(preview: StatementPreview): void {
    this.preview.set(preview);
    if (preview.columns.length) {
      this.screen.set('columns');
      return;
    }
    this.rows.set(
      preview.rows.map((row, id) => ({ ...row, id, keep: !row.duplicate && !(row.is_transfer && !row.other_account_id) })),
    );
    this.shown.set(PAGE);
    this.editing.set(null);
    this.clientKey = crypto.randomUUID();
    const age = preview.date_to ? (Date.now() - new Date(preview.date_to).getTime()) / 86_400_000 : Infinity;
    this.balance.set(preview.closing_balance !== null && age < RECENT_DAYS ? 'statement' : 'keep');
    this.screen.set('review');
  }

  change(row: ReviewRow, changes: Partial<ReviewRow>): void {
    this.rows.update((rows) => rows.map((r) => (r.id === row.id ? { ...r, ...changes } : r)));
  }

  kindOf(row: ReviewRow): 'out' | 'in' | 'transfer' {
    return row.is_transfer ? 'transfer' : row.direction;
  }

  setKind(row: ReviewRow, kind: 'out' | 'in' | 'transfer'): void {
    if (kind === 'transfer') this.change(row, { is_transfer: true, unsure: false });
    else {
      const cleared = kind === row.direction ? {} : { category_id: null, new_category: null };
      this.change(row, { is_transfer: false, direction: kind, unsure: false, ...cleared });
    }
  }

  categoriesFor(row: ReviewRow): CategoryPublic[] {
    const kind = row.direction === 'in' ? 'income' : 'expense';
    return this.categories().filter((c) => c.kind === kind);
  }

  /** The list's own value for a suggested category that doesn't exist yet. */
  readonly NEW = 'new';

  setCategory(row: ReviewRow, value: string): void {
    const suggested = this.preview()?.rows[row.id]?.new_category ?? null;
    this.change(row, value === this.NEW ? { category_id: null, new_category: suggested } : { category_id: value || null, new_category: null });
  }

  suggested(row: ReviewRow): string | null {
    const original = this.preview()?.rows[row.id];
    return original && original.direction === row.direction ? original.new_category : null;
  }

  label(row: ReviewRow): string {
    if (row.is_transfer) {
      const other = this.accounts().find((a) => a.id === row.other_account_id);
      return other ? t('Transfer · {0}', other.name) : t('Transfer · choose the account');
    }
    if (row.category_id) return this.categories().find((c) => c.id === row.category_id)?.name ?? '';
    return row.new_category ? t('{0} (new)', t(row.new_category)) : t('No category');
  }

  keepAll(on: boolean): void {
    const onlyDuplicates = this.duplicates() === this.rows().length;
    this.rows.update((rows) => rows.map((r) => ({ ...r, keep: on && (onlyDuplicates || !r.duplicate) })));
  }

  save(): void {
    const kept = this.kept();
    if (!kept.length || this.missingAccount()) return;
    this.error.set(null);
    this.step.set('save');
    this.screen.set('working');
    this.request = this.ledger
      .saveStatement({
        client_key: this.clientKey,
        account_id: this.accountId(),
        file_name: this.fileName().slice(0, 160),
        balance: this.balance(),
        closing_balance: this.preview()?.closing_balance ?? null,
        rows: kept.map(({ id, keep, duplicate, unsure, ...row }) => ({
          ...row,
          other_account_id: row.is_transfer ? row.other_account_id : null,
        })),
      })
      .subscribe({
        next: (saved) => {
          this.result.set(saved);
          this.skipped.set(this.rows().length - kept.length);
          this.forgetFile();
          this.screen.set('done');
          this.ledger.changed.next();
          this.loadCategories();
          this.loadRecent();
        },
        error: (err) => {
          this.screen.set('review');
          this.error.set(apiErrorMessage(err, t('Could not save. Nothing was added.')));
        },
      });
  }

  async undo(item: StatementImportPublic): Promise<void> {
    const sure = await this.confirm.ask({
      header: t('Undo this import?'),
      message: t('Its {0} transactions are removed and the balance goes back.', item.saved),
      confirmText: t('Undo'),
      destructive: true,
    });
    if (!sure) return;
    this.ledger.undoImport(item.id).subscribe({
      next: ({ kept }) => {
        this.toast.show(
          kept ? t('Import undone. {0} shared with friends were kept.', kept) : t('Import undone'),
        );
        this.ledger.changed.next();
        this.loadRecent();
        this.restart();
      },
      error: (err) => this.toast.error(apiErrorMessage(err, t('Could not undo this import.'))),
    });
  }

  cancel(): void {
    this.request?.unsubscribe();
    this.restart();
  }

  restart(): void {
    this.forgetFile();
    this.preview.set(null);
    this.rows.set([]);
    this.result.set(null);
    this.error.set(null);
    this.screen.set('pick');
  }

  private forgetFile(): void {
    this.file = null;
    this.password = '';
  }

  private total(direction: 'in' | 'out'): number {
    return this.kept().reduce((sum, r) => (r.direction === direction ? sum + Number(r.amount) : sum), 0);
  }

  private loadCategories(): void {
    this.ledger.listCategories().subscribe({ next: (rows) => this.categories.set(rows), error: () => undefined });
  }

  private loadRecent(): void {
    this.ledger.listImports().subscribe({ next: (rows) => this.recent.set(rows), error: () => undefined });
  }
}
