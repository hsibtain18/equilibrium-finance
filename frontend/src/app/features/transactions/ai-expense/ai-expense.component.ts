import { DecimalPipe } from '@angular/common';
import { Component, OnInit, inject, signal } from '@angular/core';
import { FormBuilder, ReactiveFormsModule, Validators } from '@angular/forms';
import { Router, RouterLink } from '@angular/router';

import {
  AccountPublic,
  AiStatus,
  CategoryPublic,
  ExpenseDraft,
} from '../../../core/api/ledger.models';
import { LedgerService } from '../../../core/api/ledger.service';

@Component({
  selector: 'app-ai-expense',
  standalone: true,
  imports: [DecimalPipe, ReactiveFormsModule, RouterLink],
  templateUrl: './ai-expense.component.html',
  styleUrl: './ai-expense.component.scss',
})
export class AiExpenseComponent implements OnInit {
  private readonly fb = inject(FormBuilder);
  private readonly ledger = inject(LedgerService);
  private readonly router = inject(Router);

  readonly accounts = signal<AccountPublic[]>([]);
  readonly categories = signal<CategoryPublic[]>([]);
  readonly aiStatus = signal<AiStatus | null>(null);
  readonly draftMeta = signal<{ source: string; model: string | null; confidence: number; warnings: string[] } | null>(
    null,
  );
  readonly parsing = signal(false);
  readonly submitting = signal(false);
  readonly error = signal<string | null>(null);
  readonly step = signal<'compose' | 'confirm'>('compose');

  readonly compose = this.fb.nonNullable.group({
    text: ['', [Validators.required, Validators.minLength(3), Validators.maxLength(500)]],
  });

  readonly form = this.fb.nonNullable.group({
    account_id: ['', Validators.required],
    category_id: [''],
    txn_type: ['expense' as 'expense' | 'income', Validators.required],
    amount: [0, [Validators.required, Validators.min(0.01)]],
    occurred_on: [new Date().toISOString().slice(0, 10), Validators.required],
    merchant: [''],
    note: [''],
  });

  ngOnInit(): void {
    this.ledger.getOnboardingStatus().subscribe({
      next: (ob) => {
        if (ob.sample_data_active) {
          void this.router.navigateByUrl('/home?sampleLock=1');
          return;
        }
        this.loadFormData();
      },
      error: () => {
        this.error.set('Could not verify ledger status.');
        void this.router.navigateByUrl('/home');
      },
    });
  }

  private loadFormData(): void {
    this.ledger.getAiStatus().subscribe({
      next: (status) => this.aiStatus.set(status),
      error: () => this.aiStatus.set(null),
    });
    this.ledger.listAccounts().subscribe({
      next: (accounts) => {
        this.accounts.set(accounts);
        if (accounts.length && !this.form.controls.account_id.value) {
          this.form.controls.account_id.setValue(accounts[0].id);
        }
      },
    });
    this.ledger.listCategories().subscribe({
      next: (categories) => this.categories.set(categories),
    });
  }

  statusLabel(): string {
    const status = this.aiStatus();
    if (!status) return 'Checking local AI…';
    if (status.llm_reachable) return `Local LLM ready · ${status.model}`;
    if (status.fallback_heuristic) return 'Offline heuristic ready (Ollama offline)';
    if (!status.enabled) return 'AI disabled in API config';
    return 'Local LLM unreachable';
  }

  parse(): void {
    if (this.compose.invalid || this.parsing()) {
      this.compose.markAllAsTouched();
      return;
    }
    this.parsing.set(true);
    this.error.set(null);
    const text = this.compose.controls.text.value.trim();
    this.ledger.parseExpenseText(text).subscribe({
      next: (res) => {
        this.parsing.set(false);
        this.applyDraft(res.draft);
        this.draftMeta.set({
          source: res.source,
          model: res.model,
          confidence: res.draft.confidence,
          warnings: res.draft.warnings ?? [],
        });
        this.step.set('confirm');
      },
      error: (err) => {
        this.parsing.set(false);
        this.error.set(err?.error?.detail ?? 'Could not parse that text.');
      },
    });
  }

  private applyDraft(draft: ExpenseDraft): void {
    const amount = draft.amount == null ? 0 : Number(draft.amount);
    const accountId =
      draft.account_id ||
      this.accounts()[0]?.id ||
      this.form.controls.account_id.value;
    this.form.patchValue({
      account_id: accountId || '',
      category_id: draft.category_id || '',
      txn_type: draft.txn_type === 'income' ? 'income' : 'expense',
      amount: Number.isFinite(amount) ? amount : 0,
      occurred_on: draft.occurred_on || new Date().toISOString().slice(0, 10),
      merchant: draft.merchant || '',
      note: draft.note || '',
    });
  }

  backToCompose(): void {
    this.step.set('compose');
    this.error.set(null);
  }

  confirm(): void {
    if (this.form.invalid || this.submitting()) {
      this.form.markAllAsTouched();
      return;
    }
    this.submitting.set(true);
    this.error.set(null);
    const value = this.form.getRawValue();
    this.ledger
      .createTransaction({
        txn_type: value.txn_type,
        account_id: value.account_id,
        category_id: value.category_id || null,
        amount: Number(value.amount),
        occurred_on: value.occurred_on,
        merchant: value.merchant || null,
        note: value.note || null,
      })
      .subscribe({
        next: () => {
          this.submitting.set(false);
          void this.router.navigateByUrl('/home');
        },
        error: (err) => {
          this.submitting.set(false);
          if (err?.status === 409) {
            void this.router.navigateByUrl('/home?sampleLock=1');
            return;
          }
          this.error.set(err?.error?.detail ?? 'Could not save transaction.');
        },
      });
  }
}
