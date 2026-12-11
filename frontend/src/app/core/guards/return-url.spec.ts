import { safeReturnUrl } from './return-url';

describe('safeReturnUrl', () => {
  it('keeps in-app paths, including query strings', () => {
    expect(safeReturnUrl('/friends/abc')).toBe('/friends/abc');
    expect(safeReturnUrl('/friends/add?tab=requests')).toBe('/friends/add?tab=requests');
  });

  it('falls back for empty, external or looping targets', () => {
    expect(safeReturnUrl(null)).toBe('/home');
    expect(safeReturnUrl('')).toBe('/home');
    expect(safeReturnUrl('https://evil.example')).toBe('/home');
    expect(safeReturnUrl('//evil.example')).toBe('/home');
    expect(safeReturnUrl('/\\evil.example')).toBe('/home');
    expect(safeReturnUrl('/auth/login')).toBe('/home');
    expect(safeReturnUrl(undefined, '/x')).toBe('/x');
  });
});
