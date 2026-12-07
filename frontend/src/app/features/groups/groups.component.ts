import { Component, OnInit, inject, signal } from '@angular/core';
import { FormBuilder, ReactiveFormsModule, Validators } from '@angular/forms';
import { RouterLink } from '@angular/router';

import { GroupPublic, PersonPublic } from '../../core/api/ledger.models';
import { LedgerService } from '../../core/api/ledger.service';

@Component({
  selector: 'app-groups',
  standalone: true,
  imports: [ReactiveFormsModule, RouterLink],
  templateUrl: './groups.component.html',
  styleUrl: './groups.component.scss',
})
export class GroupsComponent implements OnInit {
  private readonly fb = inject(FormBuilder);
  private readonly ledger = inject(LedgerService);

  readonly groups = signal<GroupPublic[]>([]);
  readonly people = signal<PersonPublic[]>([]);
  readonly selected = signal<string[]>([]);
  readonly error = signal<string | null>(null);

  readonly form = this.fb.nonNullable.group({
    name: ['', Validators.required],
    group_type: ['trip', Validators.required],
  });

  ngOnInit(): void {
    this.reload();
    this.ledger.listPeople().subscribe((p) => this.people.set(p));
  }

  reload(): void {
    this.ledger.listGroups().subscribe((g) => this.groups.set(g));
  }

  togglePerson(id: string, checked: boolean): void {
    this.selected.update((ids) =>
      checked ? Array.from(new Set([...ids, id])) : ids.filter((x) => x !== id),
    );
  }

  create(): void {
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
          this.reload();
        },
        error: (err) => this.error.set(err?.error?.detail ?? 'Could not create group'),
      });
  }
}
