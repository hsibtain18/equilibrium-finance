import { Component, OnInit, inject, signal } from '@angular/core';
import { FormBuilder, ReactiveFormsModule, Validators } from '@angular/forms';
import { Router, RouterLink } from '@angular/router';

import { LedgerService } from '../../../core/api/ledger.service';
import { SampleBannerComponent, isSampleLock } from '../../../shared/sample-banner/sample-banner.component';
import { apiErrorMessage } from '../../../core/api/api-status.service';

@Component({
  selector: 'app-category-create',
  standalone: true,
  imports: [ReactiveFormsModule, RouterLink, SampleBannerComponent],
  templateUrl: './category-create.component.html',
  styleUrl: './category-create.component.scss',
})
export class CategoryCreateComponent implements OnInit {
  private readonly fb = inject(FormBuilder);
  private readonly ledger = inject(LedgerService);
  private readonly router = inject(Router);

  readonly submitting = signal(false);
  readonly error = signal<string | null>(null);
  readonly preview = signal(false);
  readonly icons = [
    'restaurant', 'local_cafe', 'shopping_bag', 'local_grocery_store', 'directions_car', 'local_gas_station',
    'bolt', 'home', 'school', 'medical_services', 'fitness_center', 'flight',
    'movie', 'checkroom', 'pets', 'redeem', 'payments', 'work',
  ];

  ngOnInit(): void {
    this.ledger.getOnboardingStatus().subscribe({
      next: (ob) => this.preview.set(ob.sample_data_active),
    });
  }

  readonly form = this.fb.nonNullable.group({
    name: ['', [Validators.required, Validators.maxLength(80)]],
    kind: ['expense' as 'expense' | 'income', Validators.required],
    icon: [''],
  });

  submit(): void {
    if (this.preview()) return;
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
          this.error.set(apiErrorMessage(err, 'Could not create category.'));
        },
      });
  }
}
