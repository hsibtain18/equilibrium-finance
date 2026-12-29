import { registerLocaleData } from '@angular/common';

import { englishLocale } from '../locale';

export type Language = 'en' | 'ur' | 'ar';

export const LANGUAGES: { code: Language; name: string }[] = [
  { code: 'en', name: 'English' },
  { code: 'ur', name: 'اردو' },
  { code: 'ar', name: 'العربية' },
];

const STORAGE_KEY = 'eq_lang';
/** Where the date names end and the number and currency formats begin in Angular's locale data. */
const NUMBER_SYMBOLS = 13;

let current: Language = 'en';
let words: Record<string, string> = {};

export const language = (): Language => current;
export const isRtl = (): boolean => current !== 'en';

/** For `toLocaleDateString`: month names in the app's language, digits as everywhere else in the app. */
export function dateLocale(english?: string): string | undefined {
  return current === 'ur' ? 'ur-PK-u-nu-latn' : current === 'ar' ? 'ar-AE-u-nu-latn' : english;
}

const NUMBER = /^[\d.,]*$/;

/** Keep an amount or name in one piece, whichever way the text around it runs. */
export const isolate = (text: string): string => (isRtl() ? `\u2068${text}\u2069` : text);

/**
 * The text in the app's language. The English text is the key, so anything without a translation
 * (a name, a message from a newer server) simply shows as it is. `{0}`, `{1}`… take the arguments.
 */
export function t(text: string, ...args: unknown[]): string {
  const key = text.trim();
  const found = words[key];
  const out = found === undefined ? text : text.replace(key, () => found);
  return args.length
    ? out.replace(/\{(\d)\}/g, (_, i) => {
        const value = String(args[Number(i)] ?? '');
        return NUMBER.test(value) ? value : isolate(value); // a bare number has to stay joined to its %
      })
    : out;
}

/** The saved choice, or the phone's language if the app speaks it. */
function preferred(): Language {
  const known = (code: string | null | undefined) => LANGUAGES.find((l) => l.code === code?.slice(0, 2))?.code;
  try {
    const saved = known(localStorage.getItem(STORAGE_KEY));
    if (saved) return saved;
  } catch {
    // Storage is blocked: go by the phone.
  }
  return known(navigator.language) ?? 'en';
}

/** Must finish before any screen is created: texts are looked up once and do not change afterwards. */
export async function loadLanguage(lang: Language = preferred()): Promise<void> {
  const root = document.documentElement;
  try {
    if (lang === 'ur') await use(import('./ur').then((m) => m.ur), import('@angular/common/locales/ur'), 'ur');
    else if (lang === 'ar') await use(import('./ar').then((m) => m.ar), import('@angular/common/locales/ar'), 'ar');
    else words = {};
    current = lang;
  } catch {
    current = 'en';
    words = {};
  }
  root.lang = current;
  root.dir = isRtl() ? 'rtl' : 'ltr';
}

async function use(texts: Promise<Record<string, string>>, locale: Promise<{ default: unknown }>, id: string) {
  const [dictionary, dates] = await Promise.all([texts, locale]);
  words = dictionary;
  // Their day and month names, our number and money formats.
  const data = [...(dates.default as unknown[])];
  const english = englishLocale();
  for (let i = NUMBER_SYMBOLS; i < NUMBER_SYMBOLS + 6; i++) data[i] = english[i];
  registerLocaleData(data, id);
}

export function chooseLanguage(lang: Language): void {
  localStorage.setItem(STORAGE_KEY, lang);
  location.reload();
}
