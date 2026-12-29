import { Component, computed, input } from '@angular/core';
import { TPipe } from '../../core/i18n/t.pipe';

/**
 * Grey placeholder shapes shown while a screen loads, so the layout does not jump and the
 * user sees that something is on its way (the API can take a couple of seconds on a cold host).
 */
@Component({
  selector: 'app-skeleton',
  standalone: true,
  imports: [TPipe],
  template: `
    <div class="sk" role="status" [attr.aria-label]="'Loading' | t" aria-busy="true">
      @for (i of items(); track i) {
        @switch (variant()) {
          @case ('card') {
            <div class="card"><span class="line w40"></span><span class="line big"></span><span class="line w60"></span></div>
          }
          @case ('line') {
            <span class="line"></span>
          }
          @default {
            <div class="row">
              <span class="dot"></span>
              <span class="lines"><span class="line w60"></span><span class="line w40"></span></span>
              <span class="line amt"></span>
            </div>
          }
        }
      }
    </div>
  `,
  styles: `
    .sk {
      display: grid;
      gap: 0.75rem;
    }
    .row,
    .card {
      display: flex;
      align-items: center;
      gap: 0.75rem;
      padding: 0.85rem 1rem;
      border-radius: var(--eq-radius-xl, 18px);
      background: var(--eq-surface-container, rgba(255, 255, 255, 0.04));
    }
    .card {
      flex-direction: column;
      align-items: stretch;
      gap: 0.6rem;
      padding: 1.1rem 1rem;
    }
    .lines {
      flex: 1;
      display: grid;
      gap: 0.45rem;
    }
    .dot {
      width: 40px;
      height: 40px;
      flex: none;
      border-radius: 12px;
    }
    .line {
      display: block;
      height: 12px;
      border-radius: 6px;
    }
    .line.big {
      height: 28px;
      width: 55%;
    }
    .line.amt {
      width: 56px;
    }
    .w40 {
      width: 40%;
    }
    .w60 {
      width: 60%;
    }
    .dot,
    .line {
      background: linear-gradient(
        90deg,
        var(--eq-surface-container-high, rgba(255, 255, 255, 0.07)) 25%,
        var(--eq-surface-container-highest, rgba(255, 255, 255, 0.14)) 50%,
        var(--eq-surface-container-high, rgba(255, 255, 255, 0.07)) 75%
      );
      background-size: 200% 100%;
      animation: sk-shimmer 1.4s ease-in-out infinite;
    }
    @keyframes sk-shimmer {
      from {
        background-position: 200% 0;
      }
      to {
        background-position: -200% 0;
      }
    }
    @media (prefers-reduced-motion: reduce) {
      .dot,
      .line {
        animation: none;
      }
    }
  `,
})
export class SkeletonComponent {
  readonly variant = input<'row' | 'card' | 'line'>('row');
  readonly count = input(3);
  protected readonly items = computed(() => Array.from({ length: Math.max(1, this.count()) }, (_, i) => i));
}
