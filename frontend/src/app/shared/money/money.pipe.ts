import { Pipe, PipeTransform, inject } from '@angular/core';

import { CurrencyService } from '../../core/currency/currency.service';
import { formatMoney } from './money-format';

/**
 * `{{ 1200 | money }}` → "Rs 1,200"; `{{ 12.5 | money: 'USD' }}` → "$12.50"; `{{ 5 | money: null : true }}` → "+Rs 5".
 * Impure so it follows the profile currency after sign-in.
 */
@Pipe({ name: 'money', standalone: true, pure: false })
export class MoneyPipe implements PipeTransform {
  private readonly cur = inject(CurrencyService);

  transform(value: number | string | null | undefined, code?: string | null, plus = false): string {
    return formatMoney(value, this.cur.symbolFor(code ?? this.cur.code()), plus);
  }
}
