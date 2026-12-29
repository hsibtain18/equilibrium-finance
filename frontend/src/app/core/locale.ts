import { registerLocaleData } from '@angular/common';
import en from '@angular/common/locales/en';

const NUMBER_FORMATS = 14;
const CURRENCIES = 18;

/**
 * Same as Angular's built-in English, but money reads the way each country writes it:
 * "Rs 1,200", "AED 1,200" and "$1,200". The currency pipe picks the narrow symbol.
 */
export function englishLocale(): unknown[] {
  const data = [...en] as unknown[];
  const formats = [...(data[NUMBER_FORMATS] as string[])];
  formats[2] = '¤#,##0.00';
  data[NUMBER_FORMATS] = formats;
  data[CURRENCIES] = {
    ...(data[CURRENCIES] as Record<string, unknown>),
    PKR: ['PKR', 'Rs '],
    AED: ['AED', 'AED '],
    USD: ['US$', '$'],
  };
  return data;
}

export function registerAppLocale(): void {
  registerLocaleData(englishLocale(), 'en-US');
}
