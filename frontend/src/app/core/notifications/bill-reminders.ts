import { RecurringPublic } from '../api/ledger.models';
import { t } from '../i18n/t';

export interface BillReminder {
  id: number;
  title: string;
  body: string;
  at: Date;
}

/** Android wants a positive 32-bit number; the same text always gives the same one. */
export function notificationId(key: string): number {
  let hash = 0;
  for (const ch of key) hash = (Math.imul(hash, 31) + ch.charCodeAt(0)) | 0;
  return Math.abs(hash) % 2147483647 || 1;
}

/** One reminder per active rule, at 9:00 the day before it is due, if that is still ahead. */
export function billReminders(
  rules: RecurringPublic[],
  now: Date,
  money: (amount: string | number) => string,
): BillReminder[] {
  return rules.flatMap((rule) => {
    if (!rule.is_active) return [];
    const [year, month, day] = rule.next_run_on.split('-').map(Number);
    const at = new Date(year, month - 1, day - 1, 9, 0, 0);
    if (at <= now) return [];
    const label = rule.merchant || rule.category_name || (rule.txn_type === 'income' ? t('Income') : t('Payment'));
    return [
      {
        id: notificationId(`bill:${rule.id}`),
        title: t('{0} is due tomorrow', label),
        body: money(rule.amount),
        at,
      },
    ];
  });
}
