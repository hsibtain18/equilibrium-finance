import { Directive, ElementRef, Input, booleanAttribute, forwardRef, inject } from '@angular/core';
import { ControlValueAccessor, NG_VALUE_ACCESSOR } from '@angular/forms';

import { formatForInput, formatTyping, parseMoney } from './money-format';
import { MoneyCalcService } from './money-calc.service';

/**
 * Amount box that shows "1,234.56" while the form gets the number 1234.56.
 * Works with formControlName and ngModel. Empty stays empty so the placeholder shows.
 *
 * <input appMoney formControlName="amount" placeholder="0.00" />
 * <input appMoney [appMoneyDecimals]="0" ... />   whole numbers only
 * <input appMoney [appMoneyNegative]="true" ... /> allows a leading minus
 * <input appMoney appMoneyCalc ... />              opens the calculator pad on focus so several
 *                                                  amounts can be added into one
 */
@Directive({
  selector: 'input[appMoney]',
  standalone: true,
  providers: [{ provide: NG_VALUE_ACCESSOR, useExisting: forwardRef(() => MoneyInputDirective), multi: true }],
  host: {
    type: 'text',
    '[attr.inputmode]': 'appMoneyCalc ? "none" : "decimal"',
    autocomplete: 'off',
    '(input)': 'onInput()',
    '(blur)': 'onBlur()',
    '(focus)': 'openCalc()',
    '(click)': 'openCalc()',
  },
})
export class MoneyInputDirective implements ControlValueAccessor {
  @Input() appMoneyDecimals = 2;
  @Input() appMoneyNegative = false;
  /** Shows the calculator pad instead of the phone keyboard. */
  @Input({ transform: booleanAttribute }) appMoneyCalc = false;

  private readonly el = inject<ElementRef<HTMLInputElement>>(ElementRef);
  private readonly calc = inject(MoneyCalcService);
  private onChange: (value: number | null) => void = () => {};
  private onTouched: () => void = () => {};

  writeValue(value: number | string | null | undefined): void {
    this.el.nativeElement.value = formatForInput(value, this.appMoneyDecimals);
  }

  registerOnChange(fn: (value: number | null) => void): void {
    this.onChange = fn;
  }

  registerOnTouched(fn: () => void): void {
    this.onTouched = fn;
  }

  setDisabledState(disabled: boolean): void {
    this.el.nativeElement.disabled = disabled;
  }

  openCalc(): void {
    const input = this.el.nativeElement;
    if (!this.appMoneyCalc || input.disabled || this.calc.isOpenFor(input)) return;
    this.calc.open(
      {
        el: input,
        onValue: (value) => {
          input.value = formatForInput(value, this.appMoneyDecimals);
          this.onChange(value);
        },
      },
      parseMoney(input.value),
    );
    setTimeout(() => input.scrollIntoView({ block: 'center', behavior: 'smooth' }), 120);
  }

  onInput(): void {
    const input = this.el.nativeElement;
    const raw = input.value;
    const caret = input.selectionStart ?? raw.length;
    const significantBefore = raw.slice(0, caret).replace(/[^\d.-]/g, '').length;
    const next = formatTyping(raw, this.appMoneyDecimals, this.appMoneyNegative);
    if (next !== raw) {
      input.value = next;
      let seen = 0;
      let pos = 0;
      while (pos < next.length && seen < significantBefore) {
        if (/[\d.-]/.test(next[pos])) seen++;
        pos++;
      }
      input.setSelectionRange(pos, pos);
    }
    this.onChange(parseMoney(next));
  }

  onBlur(): void {
    const input = this.el.nativeElement;
    const value = parseMoney(input.value);
    input.value = formatForInput(value, this.appMoneyDecimals);
    this.onTouched();
  }
}
