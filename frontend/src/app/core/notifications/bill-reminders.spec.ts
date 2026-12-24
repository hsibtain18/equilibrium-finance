import { RecurringPublic } from '../api/ledger.models';
import { billReminders, notificationId } from './bill-reminders';

const rule = (next_run_on: string, is_active = true): RecurringPublic =>
  ({ id: next_run_on, next_run_on, is_active, merchant: 'Rent', amount: '500' }) as RecurringPublic;

describe('billReminders', () => {
  const now = new Date(2026, 11, 24, 12, 0);

  it('reminds at 9:00 the day before, only for active rules still ahead', () => {
    const list = billReminders(
      [rule('2026-12-25'), rule('2027-01-01'), rule('2027-02-01', false)],
      now,
      (a) => `Rs ${a}`,
    );
    expect(list.length).toBe(1);
    expect(list[0].at).toEqual(new Date(2026, 11, 31, 9, 0));
    expect(list[0].title).toBe('Rent is due tomorrow');
    expect(list[0].body).toBe('Rs 500');
  });

  it('keeps the same positive id for the same rule', () => {
    expect(notificationId('bill:abc')).toBe(notificationId('bill:abc'));
    expect(notificationId('bill:abc')).toBeGreaterThan(0);
  });
});
