import { Component, OnInit, inject, signal } from '@angular/core';
import { FormBuilder, ReactiveFormsModule, Validators } from '@angular/forms';
import { Router, RouterLink } from '@angular/router';

import { CategoryPublic } from '../../../core/api/ledger.models';
import { LedgerService } from '../../../core/api/ledger.service';
import { ConfirmService } from '../../../shared/confirm/confirm.service';
import { ItemActionsService } from '../../../shared/manage/item-actions.service';
import { SampleBannerComponent, isSampleLock } from '../../../shared/sample-banner/sample-banner.component';
import { apiErrorMessage } from '../../../core/api/api-status.service';
import { t } from '../../../core/i18n/t';
import { TPipe } from '../../../core/i18n/t.pipe';
import { SampleLockService } from '../../../core/onboarding/sample-lock.service';

@Component({
  selector: 'app-category-create',
  standalone: true,
  imports: [TPipe, ReactiveFormsModule, RouterLink, SampleBannerComponent],
  templateUrl: './category-create.component.html',
  styleUrl: './category-create.component.scss',
})
export class CategoryCreateComponent implements OnInit {
  private readonly sampleLock = inject(SampleLockService);
  private readonly fb = inject(FormBuilder);
  private readonly ledger = inject(LedgerService);
  private readonly router = inject(Router);
  private readonly actions = inject(ItemActionsService);
  private readonly confirm = inject(ConfirmService);

  readonly categories = signal<CategoryPublic[]>([]);

  readonly submitting = signal(false);
  readonly error = signal<string | null>(null);
  readonly preview = signal(false);
  readonly icons = [
    'restaurant', 'local_cafe', 'shopping_bag', 'local_grocery_store', 'directions_car', 'local_gas_station',
    'bolt', 'home', 'school', 'medical_services', 'fitness_center', 'flight',
    'movie', 'checkroom', 'pets', 'redeem', 'payments', 'work',
  ];

  ngOnInit(): void {
    this.load();
    this.ledger.getOnboardingStatus().subscribe({
      next: (ob) => this.preview.set(ob.sample_data_active),
    });
  }

  readonly form = this.fb.nonNullable.group({
    name: ['', [Validators.required, Validators.maxLength(80)]],
    kind: ['expense' as 'expense' | 'income', Validators.required],
    icon: [''],
  });

  load(): void {
    this.ledger.listCategories().subscribe({ next: (list) => this.categories.set(list) });
  }

  async manage(category: CategoryPublic): Promise<void> {
    if (this.preview()) return void this.sampleLock.explain();
    const action = await this.actions.menu(category.name, [
      { id: 'edit', text: t('Rename') },
      { id: 'delete', text: t('Delete category'), destructive: true },
    ]);
    if (action === 'edit') {
      const name = await this.confirm.askText({ header: t('Rename category'), value: category.name });
      if (!name?.trim()) return;
      if (await this.actions.run(this.ledger.updateCategory(category.id, { name: name.trim() }), t('Category saved.'))) this.load();
    } else if (action === 'delete') {
      const sure = await this.actions.confirmDelete(
        t('Delete "{0}"?', category.name),
        t('Its entries stay, without a category. Budgets for it are removed.'),
      );
      if (sure && (await this.actions.run(this.ledger.deleteCategory(category.id), t('Category deleted.')))) this.load();
    }
  }

  submit(): void {
    if (this.preview()) return void this.sampleLock.explain();
    if (this.form.invalid || this.submitting()) {
      this.form.markAllAsTouched();
      return;
    }
    this.submitting.set(true);
    this.error.set(null);
    const value = this.form.getRawValue();
    this.ledger
      .createCategory({
        name: value.name.trim(),
        kind: value.kind,
        icon: value.icon || null,
      })
      .subscribe({
        next: () => {
          this.submitting.set(false);
          void this.router.navigateByUrl('/transactions/new');
        },
        error: (err) => {
          this.submitting.set(false);
          if (isSampleLock(err)) {
            this.preview.set(true);
            return;
          }
          this.error.set(apiErrorMessage(err, t('Could not create category.')));
        },
      });
  }
}
