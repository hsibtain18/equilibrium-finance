import { incomingAppRoute, markSocialStart, socialReturnRoute } from './app-link';

describe('socialReturnRoute', () => {
  const back = 'com.equilibrium.finance://auth/social/callback?code=abc_-123';

  afterEach(() => localStorage.removeItem('eq_social_started'));

  it('opens the callback screen after a sign-in started here, once', () => {
    markSocialStart();
    expect(socialReturnRoute(back)).toBe('/auth/social/callback?code=abc_-123');
    expect(socialReturnRoute(back)).toBeNull();
  });

  it('passes a Google error on to the sign-in screen', () => {
    markSocialStart();
    expect(socialReturnRoute('com.equilibrium.finance://auth/login?error=oauth_denied')).toBe(
      '/auth/login?error=oauth_denied',
    );
  });

  it('ignores a link nobody here asked for, or one that is too old', () => {
    expect(socialReturnRoute(back)).toBeNull();
    markSocialStart(0);
    expect(socialReturnRoute(back, 11 * 60_000)).toBeNull();
  });

  it('opens an invite on the sign-up screen without a Google sign-in in progress', () => {
    const link =
      'com.equilibrium.finance://auth/register?email=a%40b.com&invite=tok&country=PK';
    expect(incomingAppRoute(link)).toBe('/auth/register?email=a%40b.com&invite=tok&country=PK');
    expect(incomingAppRoute('https://usplit.app/join/friends/add')).toBe('/friends/add');
  });

  it('ignores other links', () => {
    markSocialStart();
    expect(socialReturnRoute('com.equilibrium.finance://settings?x=1')).toBeNull();
    expect(socialReturnRoute('https://example.com/auth/social/callback?code=abc')).toBeNull();
    expect(socialReturnRoute(back)).not.toBeNull();
  });
});
