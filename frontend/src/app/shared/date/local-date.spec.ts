import { localToday } from './local-date';

describe('localToday', () => {
  it('uses the local calendar day just after midnight and just before it', () => {
    expect(localToday(new Date(2026, 0, 1, 0, 30))).toBe('2026-01-01');
    expect(localToday(new Date(2026, 11, 31, 23, 30))).toBe('2026-12-31');
  });
});
