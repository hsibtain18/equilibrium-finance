import { Component, computed, input } from '@angular/core';

import { SplitPerson } from '../../core/api/ledger.models';
import { AvatarComponent } from './avatar.component';
import { TPipe } from '../../core/i18n/t.pipe';

/** Small overlapping photos of the friends an expense is split with. */
@Component({
  selector: 'app-avatar-stack',
  standalone: true,
  imports: [TPipe, AvatarComponent],
  template: `
    @if (people().length) {
      <span class="stack" role="img" [attr.aria-label]="'Split with {0}' | t: names()">
        @for (p of shown(); track $index) {
          <span class="face"><app-avatar [name]="p.name" [url]="p.avatar_url" /></span>
        }
        @if (people().length > shown().length) {
          <span class="face">+{{ people().length - shown().length }}</span>
        }
      </span>
    }
  `,
  styles: `
    .stack {
      display: inline-flex;
      vertical-align: middle;
      margin-inline-end: 0.3rem;
    }

    .face {
      width: 20px;
      height: 20px;
      flex: none;
      display: grid;
      place-items: center;
      border-radius: 999px;
      background: var(--eq-surface-container-high);
      color: var(--eq-on-surface);
      box-shadow: 0 0 0 1.5px var(--eq-surface-container-lowest, var(--eq-surface));
      font-size: 8px;
      font-weight: 700;
    }

    .face + .face {
      margin-inline-start: -6px;
    }
  `,
})
export class AvatarStackComponent {
  readonly people = input([], { transform: (v: SplitPerson[] | null | undefined) => v ?? [] });
  readonly shown = computed(() => this.people().slice(0, 3));
  readonly names = computed(() => this.people().map((p) => p.name).join(', '));
}
