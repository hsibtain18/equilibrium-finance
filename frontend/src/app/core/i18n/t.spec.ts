import { DatePipe } from '@angular/common';

import { formatMoney } from '../../shared/money/money-format';
import { ar } from './ar';
import { dateLocale, isRtl, loadLanguage, t } from './t';
import { ur } from './ur';

describe('translations', () => {
  const plain = (s: string | null) => (s ?? '').replace(/[\u2066-\u2069]/g, '');
  afterEach(() => loadLanguage('en'));

  it('leaves English as written and fills in the blanks', () => {
    expect(t('Pay {0}', 'Ali')).toBe('Pay Ali');
    expect(t('$1 {0} $&', '$2')).toBe('$1 $2 $&');
    expect(isRtl()).toBeFalse();
  });

  it('switches the text, direction and dates to Urdu', async () => {
    await loadLanguage('ur');
    expect(t('Save')).toBe(ur['Save']);
    expect(plain(t('{0} of {1}', 5, 9))).toBe('9 میں سے 5');
    expect(t(' (new)')).toBe(' (نیا)'); // spacing around the words survives
    expect(document.documentElement.dir).toBe('rtl');
    expect(document.documentElement.lang).toBe('ur');
    expect(new DatePipe('ur').transform('2026-12-29', 'd MMMM y')).toBe('29 دسمبر 2026');
    expect(new Date(2026, 11, 29).toLocaleDateString(dateLocale(), { day: 'numeric', month: 'long' })).toContain('29');
  });

  it('switches to Arabic with the same digits as the rest of the app', async () => {
    await loadLanguage('ar');
    expect(t('Save')).toBe(ar['Save']);
    expect(new DatePipe('ar').transform('2026-12-29', 'd MMMM y')).toBe('29 ديسمبر 2026');
  });

  it('shows text without a translation as it is, and keeps amounts in one piece', async () => {
    await loadLanguage('ur');
    expect(t('Imtiaz Super Market')).toBe('Imtiaz Super Market');
    expect(formatMoney(-50, 'Rs')).toBe('\u2068-Rs\u00a050\u2069');
  });

  it('has the same texts in both languages', () => {
    expect(Object.keys(ur).sort()).toEqual(Object.keys(ar).sort());
  });
});
