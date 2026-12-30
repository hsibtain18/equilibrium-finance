import { DatePipe } from '@angular/common';
import { Component, OnInit, computed, inject, signal, WritableSignal } from '@angular/core';
import { FormBuilder, ReactiveFormsModule, Validators } from '@angular/forms';
import { RouterLink } from '@angular/router';

import { GroupPublic, PersonPublic } from '../../core/api/ledger.models';
import { LedgerService } from '../../core/api/ledger.service';
import { SampleBannerComponent, isSampleLock } from '../../shared/sample-banner/sample-banner.component';
import { apiErrorMessage } from '../../core/api/api-status.service';
import { EmptyStateComponent } from '../../shared/empty-state/empty-state.component';
import { AvatarComponent } from '../../shared/avatar/avatar.component';
import { t } from '../../core/i18n/t';
import { TPipe } from '../../core/i18n/t.pipe';
import { SampleLockService } from '../../core/onboarding/sample-lock.service';
import { PlanService } from '../../core/plan/plan.service';
import { PlanHintComponent } from '../../shared/plan-hint/plan-hint.component';

@Component({
  selector: 'app-groups',
  standalone: true,
  imports: [TPipe, AvatarComponent, EmptyStateComponent, ReactiveFormsModule, RouterLink, DatePipe, SampleBannerComponent, PlanHintComponent],
  templateUrl: './groups.component.html',
  styleUrl: './groups.component.scss',
})
export class GroupsComponent implements OnInit {
  private readonly sampleLock = inject(SampleLockService);
  private readonly fb = inject(FormBuilder);
  private readonly ledger = inject(LedgerService);
  private readonly plan = inject(PlanService);

  readonly groups = signal<GroupPublic[]>([]);
  readonly people = signal<PersonPublic[]>([]);
  readonly selected = signal<string[]>([]);
  readonly error = signal<string | null>(null);
  readonly loading = signal(true);
  readonly showForm = signal(false);
  readonly tab = signal<'active' | 'past'>('active');
  readonly preview = signal(false);

  readonly activeGroups = computed(() => this.groups().filter((g) => g.status === 'active'));
  readonly pastGroups = computed(() => this.groups().filter((g) => g.status !== 'active'));
  readonly visible = computed(() => (this.tab() === 'active' ? this.activeGroups() : this.pastGroups()));

  readonly form = this.fb.nonNullable.group({
    name: ['', Validators.required],
    group_type: ['trip', Validators.required],
  });

  ngOnInit(): void {
    this.ledger.getOnboardingStatus().subscribe({
      next: (ob) => this.preview.set(ob.sample_data_active),
    });
    this.reload();
    this.ledger.listPeople().subscribe((p) => this.people.set(p));
  }

  reload(): void {
    this.plan.load();
    this.ledger.listGroups().subscribe({
      next: (g) => {
        this.groups.set(g);
        this.loading.set(false);
      },
      error: () => {
        this.loading.set(false);
        this.error.set(t('Could not load trips.'));
      },
    });
  }

  togglePerson(id: string, checked: boolean): void {
    this.selected.update((ids) =>
      checked ? Array.from(new Set([...ids, id])) : ids.filter((x) => x !== id),
    );
  }

  create(): void {
    if (this.preview()) return void this.sampleLock.explain();
    if (this.form.invalid) {
      this.form.markAllAsTouched();
      return;
    }
    const v = this.form.getRawValue();
    this.ledger
      .createGroup({
        name: v.name.trim(),
        group_type: v.group_type,
        member_person_ids: this.selected(),
      })
      .subscribe({
        next: () => {
          this.form.reset({ name: '', group_type: 'trip' });
          this.selected.set([]);
          this.showForm.set(false);
          this.tab.set('active');
          this.reload();
        },
        error: (err) => {
          if (isSampleLock(err)) this.preview.set(true);
          this.error.set(apiErrorMessage(err, t('Could not create group')));
        },
      });
  }

  typeIcon(type: string): string {
    if (type === 'household') return 'home';
    if (type === 'group') return 'groups';
    return 'landscape';
  }

  /** Opens or closes a form. On sample data it says why nothing can be added, before anything is typed. */
  async toggleForm(form: WritableSignal<boolean>): Promise<void> {
    if (!form()) {
      if (this.preview()) return this.sampleLock.explain().then(() => undefined);
      if (this.plan.full('trips') && !(await this.plan.allows('trips'))) return;
    }
    form.update((open) => !open);
  }
}
