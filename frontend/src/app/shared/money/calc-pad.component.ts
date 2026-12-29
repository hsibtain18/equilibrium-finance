import { ChangeDetectionStrategy, Component, ElementRef, computed, effect, inject, viewChild } from '@angular/core';

import { CurrencyService } from '../../core/currency/currency.service';
import { CalcKey, formatExpression } from './money-calc';
import { MoneyCalcService } from './money-calc.service';
import { formatMoney } from './money-format';
import { t } from '../../core/i18n/t';
import { TPipe } from '../../core/i18n/t.pipe';

interface PadKey {
  key: CalcKey;
  text: string;
  label: string;
  op?: boolean;
}

/** Calculator that slides up while an `appMoneyCalc` amount box is focused. Mounted once in the app root. */
@Component({
  selector: 'app-calc-pad',
  standalone: true,
  imports: [TPipe],
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    @if (calc.isOpen()) {
      <div #pad class="eq-calc" role="group" [attr.aria-label]="'Calculator' | t" (mousedown)="$event.preventDefault()">
        <div class="screen" aria-live="polite">
          <p #expr class="expr" [class.hint]="!display()">{{ display() || ('Add amounts, e.g. 450 + 300 + 75' | t) }}</p>
          <p class="sum" [class.empty]="calc.total() === null">{{ calc.multi() ? '= ' : '' }}{{ totalText() }}</p>
        </div>
        <div class="keys">
          @for (k of keys; track k.key) {
            <button type="button" class="key" [class.op]="k.op" [attr.aria-label]="k.label" (click)="calc.press(k.key)">
              {{ k.text }}
            </button>
          }
        </div>
        <div class="actions">
          <button type="button" class="eq-cta-secondary" (click)="calc.press('clear')">{{ 'Clear' | t }}</button>
          <button type="button" class="eq-cta-primary" (click)="calc.useTotal()">{{ doneLabel() }}</button>
        </div>
      </div>
    }
  `,
  styles: [
    `
      :host {
        display: contents;
      }

      .eq-calc {
        position: fixed;
        left: 0;
        right: 0;
        bottom: 0;
        z-index: 100000;
        width: 100%;
        max-width: 440px;
        margin: 0 auto;
        padding: 0.5rem 0.75rem calc(0.6rem + env(safe-area-inset-bottom));
        background: var(--eq-surface-container-low);
        border: 1px solid var(--eq-outline-variant);
        border-bottom: 0;
        border-radius: 1.25rem 1.25rem 0 0;
        box-shadow: 0 -8px 28px rgba(0, 0, 0, 0.16);
        animation: calc-up 0.18s ease-out;
        user-select: none;
        -webkit-user-select: none;
        touch-action: manipulation;
      }

      @keyframes calc-up {
        from {
          transform: translateY(24px);
          opacity: 0;
        }
        to {
          transform: none;
          opacity: 1;
        }
      }

      /* Fixed height: the page reserves exactly this much room under its last field. */
      .screen {
        display: grid;
        grid-template-rows: 1.4rem 2.1rem;
        padding: 0.1rem 0.4rem 0.45rem;
        text-align: end;
      }

      .expr {
        margin: 0;
        overflow-x: auto;
        overflow-y: hidden;
        white-space: nowrap;
        scrollbar-width: none;
        font-size: 1rem;
        line-height: 1.4rem;
        color: var(--eq-on-surface-variant);
        font-variant-numeric: tabular-nums;
      }

      .expr::-webkit-scrollbar {
        display: none;
      }

      .expr.hint {
        font-size: 0.85rem;
        opacity: 0.8;
      }

      .sum {
        margin: 0;
        overflow: hidden;
        font-size: 1.55rem;
        line-height: 2.1rem;
        font-weight: 700;
        color: var(--eq-on-surface);
        font-variant-numeric: tabular-nums;
        white-space: nowrap;
      }

      .sum.empty {
        opacity: 0.4;
      }

      .keys {
        display: grid;
        grid-template-columns: repeat(4, 1fr);
        gap: 0.4rem;
      }

      .key {
        min-height: 2.8rem;
        border: 0;
        border-radius: 0.85rem;
        background: var(--eq-surface-container);
        color: var(--eq-on-surface);
        font: inherit;
        font-size: 1.3rem;
        font-weight: 500;
        cursor: pointer;
        transition: background-color 0.12s ease, transform 0.08s ease;
      }

      .key:hover {
        background: var(--eq-surface-container-high);
      }

      .key:active {
        transform: scale(0.96);
        background: var(--eq-surface-container-highest);
      }

      .key.op {
        color: var(--eq-primary);
        background: color-mix(in srgb, var(--eq-primary) 14%, var(--eq-surface-container));
        font-weight: 600;
      }

      .actions {
        display: grid;
        grid-template-columns: 1fr 2fr;
        gap: 0.4rem;
        margin-top: 0.5rem;
      }

      .actions button {
        min-height: 46px;
      }

      @media (max-height: 640px) {
        .key {
          min-height: 2.4rem;
          font-size: 1.2rem;
        }
      }
    `,
  ],
})
export class CalcPadComponent {
  protected readonly calc = inject(MoneyCalcService);
  private readonly cur = inject(CurrencyService);
  private readonly pad = viewChild<ElementRef<HTMLElement>>('pad');
  private readonly exprLine = viewChild<ElementRef<HTMLElement>>('expr');

  protected readonly keys: PadKey[] = [
    { key: '7', text: '7', label: '7' },
    { key: '8', text: '8', label: '8' },
    { key: '9', text: '9', label: '9' },
    { key: '/', text: '÷', label: t('Divide'), op: true },
    { key: '4', text: '4', label: '4' },
    { key: '5', text: '5', label: '5' },
    { key: '6', text: '6', label: '6' },
    { key: '*', text: '×', label: t('Multiply'), op: true },
    { key: '1', text: '1', label: '1' },
    { key: '2', text: '2', label: '2' },
    { key: '3', text: '3', label: '3' },
    { key: '-', text: '−', label: t('Subtract'), op: true },
    { key: '.', text: '.', label: t('Point') },
    { key: '0', text: '0', label: '0' },
    { key: 'back', text: '⌫', label: t('Backspace') },
    { key: '+', text: '+', label: t('Add'), op: true },
  ];

  protected readonly display = computed(() => formatExpression(this.calc.expr()));
  protected readonly totalText = computed(() => formatMoney(this.calc.total(), this.cur.symbol()));
  protected readonly doneLabel = computed(() =>
    this.calc.multi() && this.calc.total() !== null ? t('Use {0}', this.totalText()) : t('Done'),
  );

  constructor() {
    // A long sum keeps its newest numbers in view.
    effect(() => {
      this.display();
      const line = this.exprLine()?.nativeElement;
      if (line) setTimeout(() => (line.scrollLeft = line.scrollWidth));
    });

    // Give the page room below its last field so the pad never hides what is being filled in.
    effect(() => {
      const open = this.calc.isOpen();
      const el = this.pad()?.nativeElement;
      const root = document.documentElement;
      if (open && el) {
        root.style.setProperty('--eq-calc-h', `${el.offsetHeight}px`);
        document.body.classList.add('eq-calc-open');
      } else if (!open) {
        document.body.classList.remove('eq-calc-open');
        root.style.removeProperty('--eq-calc-h');
      }
    });
  }
}
