import { signal } from '@angular/core';
import { TestBed } from '@angular/core/testing';

import { AuthService } from '../auth/auth.service';
import { BiometricsService } from './biometrics.service';
import { LockService, MAX_TRIES } from './lock.service';

describe('LockService', () => {
  const authed = signal(true);
  let logout: jasmine.Spy;
  let recognised: boolean;

  function make(): LockService {
    TestBed.configureTestingModule({
      providers: [
        { provide: AuthService, useValue: { isAuthenticated: authed, logout } },
        { provide: BiometricsService, useValue: { available: async () => true, confirm: async () => recognised } },
      ],
    });
    return TestBed.inject(LockService);
  }

  beforeEach(() => {
    localStorage.clear();
    authed.set(true);
    logout = jasmine.createSpy('logout');
    recognised = true;
  });
  afterEach(() => localStorage.clear());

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
    expect(await svc.unlock('0000')).toBe('wrong');
    expect(svc.locked()).toBe(true);
    expect(await svc.unlock('4321')).toBe('ok');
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
    expect(await svc.tryPin('anything')).toBe('ok');
  });

  describe('wrong PINs', () => {
    beforeEach(() => {
      jasmine.clock().install();
      jasmine.clock().mockDate(new Date(2026, 0, 1));
    });
    afterEach(() => jasmine.clock().uninstall());

    async function fail(svc: LockService, times: number): Promise<string> {
      let last = '';
      for (let i = 0; i < times; i++) last = await svc.unlock('0000');
      return last;
    }

    it('makes you wait after five, even with the right PIN or after a restart', async () => {
      const svc = make();
      await svc.setPin('1234');
      svc.lock();
      expect(await fail(svc, 4)).toBe('wrong');
      expect(await fail(svc, 1)).toBe('wait');
      expect(await svc.unlock('1234')).toBe('wait');

      TestBed.resetTestingModule();
      const reopened = make();
      expect(await reopened.unlock('1234')).toBe('wait');
      jasmine.clock().tick(31_000);
      expect(await reopened.unlock('1234')).toBe('ok');
      expect(reopened.fails()).toBe(0);
    });

    it('signs out when the tries run out', async () => {
      const svc = make();
      await svc.setPin('1234');
      svc.lock();
      let last = '';
      for (let i = 0; i < MAX_TRIES; i++) {
        last = await svc.unlock('0000');
        jasmine.clock().tick(31 * 60_000);
      }
      expect(last).toBe('signed-out');
      expect(logout).toHaveBeenCalled();
    });
  });

  it('unlocks with a fingerprint only when it was turned on and recognised', async () => {
    const svc = make();
    await svc.setPin('1234');
    svc.lock();
    await svc.unlockWithBiometrics('', '');
    expect(svc.locked()).toBeTrue();

    await svc.setBiometric(true);
    recognised = false;
    await svc.unlockWithBiometrics('', '');
    expect(svc.locked()).toBeTrue();
    recognised = true;
    await svc.unlockWithBiometrics('', '');
    expect(svc.locked()).toBeFalse();
  });
});
