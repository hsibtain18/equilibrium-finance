import { DatePipe } from '@angular/common';

import { formatMoney } from '../../shared/money/money-format';
import { ar } from './ar';
import { fromServer } from './server-text';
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
    expect(formatMoney(50, 'Rs', true)).toBe('\u2068+Rs\u00a050\u2069');
    expect(formatMoney(0, 'Rs', true)).toBe('\u2068Rs\u00a00\u2069');
  });

  it('translates sentences the server filled in, and leaves the ones it does not know', async () => {
    expect(fromServer('Food budget at 95%')).toBe('Food budget at 95%');
    expect(fromServer('Food budget exceeded (2026-12)')).toBe('Food budget exceeded');
    await loadLanguage('ur');
    expect(plain(fromServer('Food budget at 95%'))).toBe('کھانا کا بجٹ 95% پر'.replace('کھانا', t('Food')));
    expect(plain(fromServer('Received PKR 1,200.00 with Ali; PKR 300.00 still open.'))).toBe('Ali سے PKR 1,200.00 مل گئے؛ PKR 300.00 اب بھی باقی۔');
    expect(plain(fromServer('Sara added “Lunch (late)” for PKR 900.00. Your share: PKR 450.00.'))).toContain('PKR 450.00');
    expect(fromServer("You can't add yourself")).not.toBe('');
    expect(fromServer('Something new happened')).toBe('Something new happened');
    expect(plain(fromServer('You have spent 5,925 of 6,000 PKR on Food this month (99%).'))).not.toContain('this month');
    expect(fromServer(null)).toBe('');
    expect(fromServer('Monthly', true)).toBe('Monthly'); // the user's own note
    expect(plain(fromServer('Transfer to Cash', true))).toBe('Cash میں منتقلی');
    expect(t('{0} budget at {1}%', 'X', 95)).toContain('\u206895%\u2069');
  });

  it('has the same texts in both languages', () => {
    expect(Object.keys(ur).sort()).toEqual(Object.keys(ar).sort());
  });
});
