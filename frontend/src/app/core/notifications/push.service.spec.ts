import { pushRoute } from './push.service';

describe('pushRoute', () => {
  it('opens the screens the server sends people to', () => {
    expect(pushRoute({ route: '/friends/add?tab=requests' })).toBe('/friends/add?tab=requests');
    expect(pushRoute({ route: '/friends/3f1c' })).toBe('/friends/3f1c');
    expect(pushRoute({ route: '/groups/9a2b' })).toBe('/groups/9a2b');
    expect(pushRoute({ route: '/friends' })).toBe('/friends');
  });

  it('ignores anything else', () => {
    expect(pushRoute(undefined)).toBeNull();
    expect(pushRoute({})).toBeNull();
    expect(pushRoute({ route: 'https://example.com' })).toBeNull();
    expect(pushRoute({ route: '/settings' })).toBeNull();
    expect(pushRoute({ route: '/friendsx' })).toBeNull();
  });
});
