import { signal } from '@angular/core';
import { TestBed } from '@angular/core/testing';

import { AuthService } from '../auth/auth.service';
import { LockService } from './lock.service';

describe('LockService', () => {
  const authed = signal(true);

  function make(): LockService {
    TestBed.configureTestingModule({
      providers: [{ provide: AuthService, useValue: { isAuthenticated: authed } }],
    });
    return TestBed.inject(LockService);
  }

  beforeEach(() => {
    localStorage.clear();
    authed.set(true);
  });

  it('is off by default and never stores the PIN itself', async () => {
    const svc = make();
    expect(svc.enabled()).toBe(false);
    expect(svc.locked()).toBe(false);
    await svc.setPin('1234');
    expect(svc.enabled()).toBe(true);
    expect(JSON.stringify({ ...localStorage })).not.toContain('1234');
  });

  it('unlocks only with the right PIN', async () => {
    const svc = make();
    await svc.setPin('4321');
    svc.lock();
    expect(svc.locked()).toBe(true);
    expect(await svc.unlock('0000')).toBe(false);
    expect(svc.locked()).toBe(true);
    expect(await svc.unlock('4321')).toBe(true);
    expect(svc.locked()).toBe(false);
  });

  it('starts locked when a PIN already exists on a cold open', async () => {
    const first = make();
    await first.setPin('1111');
    TestBed.resetTestingModule();
    expect(make().locked()).toBe(true);
  });

  it('clear removes the PIN and the lock', async () => {
    const svc = make();
    await svc.setPin('2222');
    svc.lock();
    svc.clear();
    expect(svc.enabled()).toBe(false);
    expect(svc.locked()).toBe(false);
    expect(await svc.verify('anything')).toBe(true);
  });
});
