import { Component, input, output } from '@angular/core';
import { RouterLink } from '@angular/router';

/** One look for every "nothing here yet" screen: an icon, what it means, and the next step. */
@Component({
  selector: 'app-empty-state',
  standalone: true,
  imports: [RouterLink],
  template: `
    <article class="empty" aria-live="polite">
      <span class="material-symbols-outlined ico" aria-hidden="true">{{ icon() }}</span>
      <h3>{{ title() }}</h3>
      @if (body()) {
        <p>{{ body() }}</p>
      }
      @if (actionLabel() && actionLink()) {
        <a class="cta" [routerLink]="actionLink()">{{ actionLabel() }}</a>
      } @else if (actionLabel()) {
        <button type="button" class="cta" (click)="action.emit()">{{ actionLabel() }}</button>
      }
    </article>
  `,
  styles: `
    .empty {
      display: grid;
      justify-items: center;
      gap: 0.4rem;
      padding: 1.75rem 1.25rem;
      border-radius: var(--eq-radius-xl, 18px);
      background: var(--eq-surface-container, rgba(255, 255, 255, 0.04));
      text-align: center;
    }
    .ico {
      font-size: 40px;
      color: var(--eq-on-surface-variant);
    }
    h3 {
      margin: 0;
      font-size: 16px;
      color: var(--eq-on-surface);
    }
    p {
      margin: 0;
      max-width: 28ch;
      font-size: 13px;
      color: var(--eq-on-surface-variant);
    }
    .cta {
      display: inline-flex;
      align-items: center;
      justify-content: center;
      min-height: 44px;
      margin-top: 0.5rem;
      padding: 0 1.25rem;
      border: 0;
      border-radius: 999px;
      background: var(--eq-primary-container);
      color: #fff;
      font-weight: 600;
      font-size: 14px;
      text-decoration: none;
      cursor: pointer;
    }
  `,
})
export class EmptyStateComponent {
  readonly icon = input('inbox');
  readonly title = input.required<string>();
  readonly body = input('');
  readonly actionLabel = input('');
  readonly actionLink = input<string | unknown[] | null>(null);
  readonly action = output<void>();
}
