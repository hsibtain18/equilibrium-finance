import { Injectable, computed, signal } from '@angular/core';

import { CalcKey, evaluateExpression, expressionFromValue, hasOperator, pressKey } from './money-calc';

export interface CalcTarget {
  /** The amount box the pad is attached to. */
  el: HTMLInputElement;
  /** Called with the running total after every key (null when nothing is entered). */
  onValue: (value: number | null) => void;
}

const PAD_SELECTOR = '.eq-calc';

/**
 * One calculator pad shared by every amount box that opts in with `appMoneyCalc`.
 * The pad owns the expression ("1200+350+75"); the box mirrors the running total.
 * A physical keyboard works too: digits, + - * /, Backspace, Enter (use total) and Escape.
 */
@Injectable({ providedIn: 'root' })
export class MoneyCalcService {
  readonly isOpen = signal(false);
  readonly expr = signal('');
  readonly total = computed(() => evaluateExpression(this.expr()));
  /** True once more than one amount is being added up. */
  readonly multi = computed(() => hasOperator(this.expr()));

  private target: CalcTarget | null = null;

  constructor() {
    document.addEventListener('keydown', (e) => this.onKey(e), true);
    document.addEventListener('pointerdown', (e) => this.onOutside(e.target), true);
    document.addEventListener('focusin', (e) => this.onOutside(e.target), true);
  }

  isOpenFor(el: HTMLInputElement): boolean {
    return this.isOpen() && this.target?.el === el;
  }

  open(target: CalcTarget, current: number | null): void {
    if (this.isOpenFor(target.el)) return;
    this.release();
    this.target = target;
    target.el.readOnly = true; // stops paste and stray keys; the pad is the only editor
    this.expr.set(expressionFromValue(current));
    this.isOpen.set(true);
  }

  press(key: CalcKey): void {
    this.expr.set(pressKey(this.expr(), key));
    this.target?.onValue(this.total());
  }

  /** Keeps the total as the amount and closes. */
  useTotal(): void {
    const total = this.total();
    if (total !== null) this.expr.set(String(total));
    this.target?.onValue(total);
    this.close();
  }

  close(): void {
    const el = this.target?.el;
    this.release();
    this.isOpen.set(false);
    el?.blur();
  }

  private release(): void {
    if (this.target) this.target.el.readOnly = false;
    this.target = null;
  }

  private onOutside(node: EventTarget | null): void {
    if (!this.isOpen() || !this.target) return;
    const el = node as HTMLElement | null;
    if (el && (el === this.target.el || el.closest?.(PAD_SELECTOR))) return;
    this.close();
  }

  private onKey(e: KeyboardEvent): void {
    if (!this.isOpen() || !this.target) return;
    if (e.ctrlKey || e.metaKey || e.altKey) return;

    const k = e.key;
    let key: CalcKey | null = null;
    if (/^\d$/.test(k) || k === '.') key = k as CalcKey;
    else if (k === '+' || k === '-' || k === '*' || k === '/') key = k;
    else if (k === 'x' || k === 'X') key = '*';
    else if (k === 'Backspace') key = 'back';
    else if (k === 'Delete') key = 'clear';

    if (key) {
      e.preventDefault();
      this.press(key);
    } else if (k === 'Enter' || k === '=') {
      e.preventDefault();
      this.useTotal();
    } else if (k === 'Escape') {
      e.preventDefault();
      this.close();
    } else if (k === 'Tab') {
      this.close();
    }
  }
}
