import { accountJustCreated } from './social-callback.component';

describe('accountJustCreated', () => {
  const now = Date.parse('2026-12-28T12:00:00Z');

  it('is true for an account created during this sign-in', () => {
    expect(accountJustCreated({ created_at: '2026-12-28T11:59:00Z' }, now)).toBeTrue();
  });

  it('is false for an account that already existed', () => {
    expect(accountJustCreated({ created_at: '2026-12-20T11:59:00Z' }, now)).toBeFalse();
  });

  it('is true when the server clock is slightly ahead of the phone', () => {
    expect(accountJustCreated({ created_at: '2026-12-28T12:01:00Z' }, now)).toBeTrue();
  });
});
