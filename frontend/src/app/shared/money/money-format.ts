/**
 * Money text in one style everywhere: comma thousands, a point for decimals, never more than two
 * decimals. Whole amounts show no decimals ("Rs 1,200"); anything with cents shows two ("Rs 12.50").
 */

import { isolate } from '../../core/i18n/t';

const GROUPING = new Intl.NumberFormat('en-US', { maximumFractionDigits: 0 });

export function groupDigits(digits: string): string {
  if (!digits) return '';
  return GROUPING.format(Number(digits.replace(/^0+(?=\d)/, '')));
}

/** "1,200", "12.50", "0.05". Rounds to two decimals. */
export function formatAmount(value: number): string {
  const rounded = Math.round(Math.abs(value) * 100) / 100;
  const whole = Number.isInteger(rounded);
  return rounded.toLocaleString('en-US', {
    minimumFractionDigits: whole ? 0 : 2,
    maximumFractionDigits: 2,
  });
}

/** "Rs 1,200", "-Rs 50.25", "$1,200", or "+Rs 1,200" with `plus`. The symbol is joined with a no-break space so it never wraps alone. */
export function formatMoney(value: number | string | null | undefined, symbol: string, plus = false): string {
  const n = Number(value ?? 0);
  const safe = Number.isFinite(n) ? n : 0;
  const text = formatAmount(safe);
  const sign = safe < 0 && Math.round(Math.abs(safe) * 100) > 0 ? '-' : plus && safe > 0 ? '+' : '';
  return isolate(symbol === '$' ? `${sign}$${text}` : `${sign}${symbol}\u00a0${text}`);
}

/** Text typed into an amount box → number, or null when empty. Commas are ignored. */
export function parseMoney(text: string | null | undefined): number | null {
  const clean = (text ?? '').replace(/,/g, '').trim();
  if (!clean || clean === '-' || clean === '.' || clean === '-.') return null;
  const n = Number(clean);
  return Number.isFinite(n) ? n : null;
}

/**
 * Cleans what the user typed: digits, one point, at most `decimals` decimals, commas re-inserted.
 * A trailing point is kept while typing ("12." stays "12.").
 */
export function formatTyping(raw: string, decimals = 2, allowNegative = false): string {
  let text = raw.replace(/[^\d.-]/g, '');
  const negative = allowNegative && text.startsWith('-');
  text = text.replace(/-/g, '');
  const dot = text.indexOf('.');
  let whole = dot === -1 ? text : text.slice(0, dot);
  let frac = dot === -1 ? '' : text.slice(dot + 1).replace(/\./g, '');
  if (decimals <= 0) frac = '';
  frac = frac.slice(0, decimals);
  if (whole === '' && dot !== -1 && decimals > 0) whole = '0';
  const grouped = groupDigits(whole);
  const point = dot !== -1 && decimals > 0 ? '.' : '';
  return `${negative ? '-' : ''}${grouped}${point}${frac}`;
}

/** Width in `ch` for a big amount box that grows with what is typed. */
export function amountWidthCh(value: number | string | null | undefined, min = 4): number {
  return Math.max(min, formatForInput(value).length) + 1;
}

/** Value written into a box from the model: "1,200" or "12.50". */
export function formatForInput(value: number | string | null | undefined, decimals = 2): string {
  const n = typeof value === 'string' ? parseMoney(value) : value;
  if (n === null || n === undefined || !Number.isFinite(n)) return '';
  const fixed = Math.round(Math.abs(n) * 10 ** decimals) / 10 ** decimals;
  const text = fixed.toLocaleString('en-US', {
    minimumFractionDigits: Number.isInteger(fixed) || decimals === 0 ? 0 : decimals,
    maximumFractionDigits: decimals,
  });
  return n < 0 ? `-${text}` : text;
}
