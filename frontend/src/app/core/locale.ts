import { registerLocaleData } from '@angular/common';
import en from '@angular/common/locales/en';

const NUMBER_FORMATS = 14;

/** Same as Angular's built-in English, but money reads "Rs 1,200" like the rest of the app. */
export function registerAppLocale(): void {
  const data = [...en] as unknown[];
  const formats = [...(data[NUMBER_FORMATS] as string[])];
  formats[2] = '¤ #,##0.00';
  data[NUMBER_FORMATS] = formats;
  registerLocaleData(data, 'en-US');
}
