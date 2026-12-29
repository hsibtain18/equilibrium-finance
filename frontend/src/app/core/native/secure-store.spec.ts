import { TestBed } from '@angular/core/testing';

import { SECRET_BACKEND, SecretBackend, SecureStore } from './secure-store';

describe('SecureStore', () => {
  let vault: Map<string, string>;
  let backend: SecretBackend | null;

  const make = () => {
    TestBed.resetTestingModule();
    TestBed.configureTestingModule({ providers: [{ provide: SECRET_BACKEND, useValue: async () => backend }] });
    return TestBed.inject(SecureStore);
  };

  beforeEach(() => {
    localStorage.clear();
    vault = new Map();
    backend = {
      getItem: async (k) => vault.get(k) ?? null,
      setItem: async (k, v) => void vault.set(k, v),
      removeItem: async (k) => void vault.delete(k),
    };
  });
  afterEach(() => localStorage.clear());

  it('keeps secrets out of localStorage and has them after a restart', async () => {
    const first = make();
    await first.load();
    first.set('eq_refresh_token', 'secret');
    await first.settled();
    expect(JSON.stringify({ ...localStorage })).not.toContain('secret');

    const second = make();
    await second.load();
    expect(second.get('eq_refresh_token')).toBe('secret');
  });

  it('moves the tokens of an earlier version, so an update does not sign anyone out', async () => {
    localStorage.setItem('eq_access_token', 'old');
    const store = make();
    await store.load();
    expect(store.get('eq_access_token')).toBe('old');
    expect(vault.get('eq_access_token')).toBe('old');
    expect(localStorage.getItem('eq_access_token')).toBeNull();
  });

  it('drops secrets left behind by an uninstalled copy', async () => {
    vault.set('eq_refresh_token', 'stale');
    const store = make();
    await store.load();
    expect(store.get('eq_refresh_token')).toBeNull();
    expect(vault.size).toBe(0);
  });

  it('starts signed out, not stuck, when the phone cannot read its storage', async () => {
    localStorage.setItem('eq_installed', '1');
    backend!.getItem = async () => {
      throw new Error('broken');
    };
    spyOn(console, 'error');
    const store = make();
    await store.load();
    expect(store.get('eq_access_token')).toBeNull();
  });

  it('uses localStorage in a browser', async () => {
    backend = null;
    const store = make();
    await store.load();
    store.set('eq_access_token', 'web');
    expect(localStorage.getItem('eq_access_token')).toBe('web');
  });
});
