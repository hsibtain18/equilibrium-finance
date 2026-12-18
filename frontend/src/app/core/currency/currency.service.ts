import { Injectable, computed, signal } from '@angular/core';

import { formatMoney } from '../../shared/money/money-format';

const STORAGE_KEY = 'eq_currency';

export interface CurrencyInfo {
  code: string;
  /** What goes in front of an amount in plain text: "Rs", "AED" or "$". */
  symbol: string;
  locale: string;
  /** Familiar names used in input placeholders, so examples look local. */
  bank: string;
  wallet: string;
  friend: string;
  /** Typical-amount scale versus Pakistan, for placeholder examples. */
  scale: number;
}

const KNOWN: Record<string, CurrencyInfo> = {
  PKR: { code: 'PKR', symbol: 'Rs', locale: 'en-PK', bank: 'HBL', wallet: 'JazzCash', friend: 'Ali', scale: 1 },
  AED: { code: 'AED', symbol: 'AED', locale: 'en-AE', bank: 'Emirates NBD', wallet: 'Careem Pay', friend: 'Omar', scale: 0.03 },
  USD: { code: 'USD', symbol: '$', locale: 'en-US', bank: 'Chase', wallet: 'Venmo', friend: 'Mike', scale: 0.01 },
};

/**
 * A profile has exactly one currency, fixed by its country. Screens read it from here instead of
 * hard-coding "PKR". AuthService keeps it in step with the signed-in user.
 */
@Injectable({ providedIn: 'root' })
export class CurrencyService {
  private readonly current = signal<string>(CurrencyService.stored());

  readonly code = this.current.asReadonly();
  readonly info = computed<CurrencyInfo>(() => KNOWN[this.current()] ?? { code: this.current(), symbol: this.current(), locale: 'en-US', bank: 'Chase', wallet: 'Venmo', friend: 'Mike', scale: 0.01 });
  readonly symbol = computed(() => this.info().symbol);

  set(code: string | null | undefined): void {
    const next = (code || 'PKR').toUpperCase();
    this.current.set(next);
    localStorage.setItem(STORAGE_KEY, next);
  }

  reset(): void {
    this.current.set('PKR');
    localStorage.removeItem(STORAGE_KEY);
  }

  /** "Rs 1,200", "AED 12.50" or "$1,200": commas, and two decimals only when there are cents. */
  format(amount: number | string): string {
    return formatMoney(amount, this.info().symbol);
  }

  /** Symbol for any currency code, e.g. a transaction recorded in another currency. */
  symbolFor(code: string | null | undefined): string {
    const key = (code || this.current()).toUpperCase();
    return KNOWN[key]?.symbol ?? key;
  }

  private static stored(): string {
    try {
      return localStorage.getItem(STORAGE_KEY) || 'PKR';
    } catch {
      return 'PKR';
    }
  }
}
