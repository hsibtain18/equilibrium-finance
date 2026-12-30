import { DatePipe, TitleCasePipe, formatDate } from '@angular/common';
import { ToastService } from '../../../shared/toast/toast.service';
import { AuthService } from '../../../core/auth/auth.service';
import { ShareCard, shareCard } from '../../../shared/share-card/share-card';
import { formatMoney } from '../../../shared/money/money-format';
import { isRtl } from '../../../core/i18n/t';
import { FEATURES } from '../../../core/features';
import { Component, DestroyRef, OnInit, LOCALE_ID, computed, inject, signal } from '@angular/core';
import { takeUntilDestroyed } from '@angular/core/rxjs-interop';
import { FormBuilder, ReactiveFormsModule, Validators } from '@angular/forms';
import { ActivatedRoute, Router, RouterLink } from '@angular/router';

import { AccountPublic, CategoryPublic, SplitLine, TransactionEditPublic, TransactionPublic } from '../../../core/api/ledger.models';
import { LedgerService } from '../../../core/api/ledger.service';
import { saveBinaryFile } from '../../../shared/files/save-file';
import { AvatarComponent } from '../../../shared/avatar/avatar.component';
import { SampleBannerComponent, isSampleLock } from '../../../shared/sample-banner/sample-banner.component';
import { apiErrorMessage } from '../../../core/api/api-status.service';
import { CurrencyService } from '../../../core/currency/currency.service';
import { SkeletonComponent } from '../../../shared/skeleton/skeleton.component';
import { TransactionActionsService } from '../../../shared/transactions/transaction-actions.service';
import { MoneyPipe } from '../../../shared/money/money.pipe';
import { MoneyInputDirective } from '../../../shared/money/money-input.directive';
import { t } from '../../../core/i18n/t';
import { fromServer } from '../../../core/i18n/server-text';
import { TPipe } from '../../../core/i18n/t.pipe';
import { SampleLockService } from '../../../core/onboarding/sample-lock.service';

@Component({
  selector: 'app-transaction-detail',
  standalone: true,
  imports: [TPipe, AvatarComponent, MoneyInputDirective, MoneyPipe, SkeletonComponent, DatePipe, ReactiveFormsModule, RouterLink, SampleBannerComponent, TitleCasePipe],
  templateUrl: './transaction-detail.component.html',
  styleUrl: './transaction-detail.component.scss',
})
export class TransactionDetailComponent implements OnInit {
  private readonly sampleLock = inject(SampleLockService);
  readonly receiptUpload = FEATURES.receiptUpload;
  private readonly soonToast = inject(ToastService);
  protected readonly cur = inject(CurrencyService);
  private readonly route = inject(ActivatedRoute);
  private readonly destroyRef = inject(DestroyRef);
  private readonly router = inject(Router);
  private readonly fb = inject(FormBuilder);
  private readonly ledger = inject(LedgerService);
  private readonly actions = inject(TransactionActionsService);
  private readonly auth = inject(AuthService);
  private readonly locale = inject(LOCALE_ID);
  readonly deleting = signal(false);

  readonly txn = signal<TransactionPublic | null>(null);
  readonly edits = signal<TransactionEditPublic[]>([]);
  readonly splits = signal<SplitLine[]>([]);
  /** A link typed into the expense; uploaded files use the two signals below. */
  readonly receiptPreview = signal<string | null>(null);
  readonly receiptBlob = signal<Blob | null>(null);
  readonly receiptImage = signal<string | null>(null);
  readonly saving = signal(false);
  readonly message = signal<string | null>(null);
  readonly preview = signal(false);
  readonly error = signal<string | null>(null);

  readonly accounts = signal<AccountPublic[]>([]);
  readonly categories = signal<CategoryPublic[]>([]);
  /** Income and transfers are changed right here; an expense opens the full expense form. */
  readonly editing = signal(false);

  readonly canEdit = computed(() => this.txn()?.can_edit !== false);
  readonly title = computed(() => {
    const row = this.txn();
    return row?.merchant || fromServer(row?.note, true) || (row?.category_name && t(row.category_name)) || (row?.txn_type === 'transfer' ? t('Transfer') : t('Transaction'));
  });
  readonly tags = computed(() =>
    (this.txn()?.tags ?? '')
      .split(',')
      .map((t) => t.trim())
      .filter(Boolean),
  );
  readonly transferTo = computed(
    () => this.accounts().find((a) => a.id === this.txn()?.transfer_account_id)?.name ?? null,
  );
  /** Whoever added the expense paid whatever the friends did not. */
  readonly ownerPaid = computed(
    () => Number(this.txn()?.amount ?? 0) - this.splits().reduce((sum, l) => sum + (l.is_owner ? 0 : Number(l.paid)), 0),
  );

  readonly form = this.fb.nonNullable.group({
    account_id: ['', Validators.required],
    category_id: [''],
    merchant: [''],
    note: [''],
    tags: [''],
    occurred_on: ['', Validators.required],
    amount: [null as number | null, [Validators.required, Validators.min(0.01)]],
  });

  ngOnInit(): void {
    this.destroyRef.onDestroy(() => this.forgetReceipt());
    // The panel stays mounted while the user taps another row, so follow the id.
    this.route.paramMap.pipe(takeUntilDestroyed(this.destroyRef)).subscribe((params) => {
      const id = params.get('id');
      if (!id) {
        this.error.set(t('Missing transaction id'));
        return;
      }
      this.txn.set(null);
      this.splits.set([]);
      this.editing.set(false);
      this.message.set(null);
      this.error.set(null);
      this.ledger.getOnboardingStatus().subscribe({
        next: (ob) => {
          this.preview.set(ob.sample_data_active);
          this.load(id);
        },
        error: () => this.load(id),
      });
    });
  }

  load(id: string): void {
    this.ledger.getTransaction(id).subscribe({
      next: (txn) => {
        this.txn.set(txn);
        this.showReceipt(txn.receipt_url);
        this.form.patchValue({
          account_id: txn.account_id,
          category_id: txn.category_id ?? '',
          merchant: txn.merchant ?? '',
          note: txn.note ?? '',
          tags: txn.tags ?? '',
          occurred_on: txn.occurred_on,
          amount: Number(txn.amount),
        });
        if (txn.txn_type === 'transfer') this.loadAccounts();
        if (txn.can_edit !== false) this.loadEdits(id);
      },
      error: () => this.error.set(t('Transaction not found')),
    });
    this.ledger.listSplits(id).subscribe({
      next: (lines) => this.splits.set(lines),
      error: () => this.splits.set([]),
    });
  }

  private loadEdits(id: string): void {
    this.ledger.listEdits(id).subscribe({
      next: (edits) => this.edits.set(edits),
      error: () => this.edits.set([]),
    });
  }

  private loadAccounts(): void {
    if (!this.accounts().length) this.ledger.listAccounts().subscribe((a) => this.accounts.set(a));
  }

  edit(): void {
    const txn = this.txn();
    if (this.preview()) return void this.sampleLock.explain();
    if (!txn) return;
    if (txn.txn_type === 'expense') {
      void this.router.navigate(['/expenses', txn.id, 'edit']);
      return;
    }
    this.message.set(null);
    this.loadAccounts();
    if (txn.txn_type === 'income') {
      this.ledger.listCategories('income').subscribe((c) => this.categories.set(c));
    }
    this.editing.set(true);
  }

  /** What is left between this person and whoever paid, in words. */
  /** The bill and who has which share, worded for the person it is sent to. */
  pictureCard(): ShareCard | null {
    const row = this.txn();
    if (!row) return null;
    const money = (value: string | number) => formatMoney(value, this.cur.symbolFor(row.currency_code));
    const me = this.auth.currentUser()?.full_name || t('Me');
    const type = row.txn_type === 'income' ? t('Income') : row.txn_type === 'transfer' ? t('Transfer') : t('Expense');
    return {
      title: this.title(),
      subtitle: formatDate(row.occurred_on, 'EEE, d MMM y', this.locale),
      amountLabel: row.category_name ? `${type} · ${t(row.category_name)}` : type,
      amount: money(row.amount),
      rows: this.splits().map((line) => {
        const paid = this.paidBy(line);
        const open = line.iou_status === 'open' ? t('{0} still open', money(line.iou_remaining)) : '';
        return {
          label: line.is_you ? me : t(line.name),
          sub: [paid > 0 ? t('paid {0}', money(paid)) : '', open].filter(Boolean).join(' · '),
          value: money(line.amount),
        };
      }),
      more: (count) => t('and {0} more', count),
      rtl: isRtl(),
    };
  }

  async sharePicture(): Promise<void> {
    const card = this.pictureCard();
    if (!card) return;
    try {
      await shareCard(card, 'usplit-transaction.png');
    } catch {
      this.error.set(t('Could not make the picture.'));
    }
  }

  owing(line: SplitLine): string {
    const open = line.iou_status === 'open';
    if (this.canEdit()) {
      if (line.is_you) return t('Your share');
      if (open) return line.iou_direction === 'i_owe' ? t('You owe') : t('Owes you');
    } else {
      if (line.is_owner) return t('Paid the bill');
      if (open && line.iou_direction === 'i_owe') return line.is_you ? t('You get back') : t('Gets back');
      if (open) return line.is_you ? t('You owe') : t('Owes');
    }
    return line.iou_status === 'settled' ? t('Settled') : t('Paid');
  }

  paidBy(line: SplitLine): number {
    return line.is_owner ? this.ownerPaid() : Number(line.paid);
  }

  private showReceipt(path: string | null | undefined): void {
    this.forgetReceipt();
    if (!path?.startsWith('/api/v1/receipts/')) {
      this.receiptPreview.set(this.ledger.receiptAbsoluteUrl(path));
      return;
    }
    this.receiptPreview.set(null);
    this.ledger.getReceipt(path).subscribe({
      next: (blob) => {
        this.receiptBlob.set(blob);
        if (blob.type.startsWith('image/')) this.receiptImage.set(URL.createObjectURL(blob));
      },
      error: (err) => this.error.set(apiErrorMessage(err, t('Could not load the receipt'))),
    });
  }

  private forgetReceipt(): void {
    const image = this.receiptImage();
    if (image) URL.revokeObjectURL(image);
    this.receiptImage.set(null);
    this.receiptBlob.set(null);
  }

  saveReceipt(): void {
    const blob = this.receiptBlob();
    const path = this.txn()?.receipt_url;
    if (!blob || !path) return;
    const extension = path.slice(path.lastIndexOf('.'));
    saveBinaryFile(blob, `receipt${extension}`).catch(() => this.error.set(t('Could not save the receipt')));
  }

  save(): void {
    if (this.preview()) return void this.sampleLock.explain();
    const current = this.txn();
    if (!current || this.form.invalid || this.saving()) {
      this.form.markAllAsTouched();
      return;
    }
    this.saving.set(true);
    this.error.set(null);
    const v = this.form.getRawValue();
    this.ledger
      .updateTransaction(current.id, {
        merchant: v.merchant || '',
        note: v.note || '',
        tags: v.tags || '',
        occurred_on: v.occurred_on,
        amount: v.amount ?? undefined,
        ...(current.txn_type === 'transfer' ? {} : { account_id: v.account_id, category_id: v.category_id || null }),
      })
      .subscribe({
        next: (txn) => {
          this.txn.set(txn);
          this.saving.set(false);
          this.editing.set(false);
          this.message.set(t('Saved'));
          this.load(txn.id);
        },
        error: (err) => {
          this.saving.set(false);
          if (isSampleLock(err)) {
            this.preview.set(true);
            return;
          }
          this.error.set(apiErrorMessage(err, t('Could not save')));
        },
      });
  }

  remove(): void {
    const current = this.txn();
    if (this.preview()) return void this.sampleLock.explain();
    if (!current || this.deleting()) return;
    this.deleting.set(true);
    this.actions.remove([current]).subscribe((outcome) => {
      this.deleting.set(false);
      if (outcome.deleted.length) {
        void this.router.navigate(['/transactions']);
      } else {
        this.error.set(outcome.failed[0]?.reason ?? t('Could not delete'));
      }
    });
  }

  onReceiptSelected(event: Event): void {
    if (this.preview()) return void this.sampleLock.explain();
    const current = this.txn();
    const input = event.target as HTMLInputElement;
    const file = input.files?.[0];
    if (!current || !file) return;
    this.ledger.uploadReceipt(current.id, file).subscribe({
      next: (txn) => {
        this.txn.set(txn);
        this.message.set(t('Receipt uploaded'));
        this.load(txn.id);
      },
      error: (err) => {
        if (isSampleLock(err)) {
          this.preview.set(true);
          return;
        }
        this.error.set(apiErrorMessage(err, t('Receipt upload failed')));
      },
    });
    input.value = '';
  }

  receiptSoon(): void {
    this.soonToast.show(t('Receipt upload is coming soon.'), { kind: 'info' });
  }
}

