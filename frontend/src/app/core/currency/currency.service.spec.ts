import { CurrencyPipe } from '@angular/common';
import { TestBed } from '@angular/core/testing';

import '../locale';
import { CurrencyService } from './currency.service';

describe('CurrencyService', () => {
  let svc: CurrencyService;

  beforeEach(() => {
    localStorage.clear();
    TestBed.configureTestingModule({});
    svc = TestBed.inject(CurrencyService);
  });

  it('defaults to PKR and follows the profile currency', () => {
    expect(svc.code()).toBe('PKR');
    svc.set('AED');
    expect(svc.code()).toBe('AED');
    expect(svc.symbol()).toBe('AED');
    svc.set('USD');
    expect(svc.symbol()).toBe('$');
    svc.reset();
    expect(svc.code()).toBe('PKR');
  });

  it('formats plain text per currency', () => {
    expect(svc.format(1200)).toBe('Rs 1,200');
    svc.set('AED');
    expect(svc.format(1200)).toBe('AED 1,200');
    svc.set('USD');
    expect(svc.format(1200)).toBe('$1,200');
  });

  it('currency pipe shows the right symbol for each profile currency', () => {
    const pipe = new CurrencyPipe('en-US');
    expect(pipe.transform(1200, 'PKR', 'symbol-narrow', '1.0-0')).toContain('Rs');
    expect(pipe.transform(1200, 'AED', 'symbol-narrow', '1.0-0')).toContain('AED');
    expect(pipe.transform(1200, 'USD', 'symbol-narrow', '1.0-0')).toBe('$1,200');
  });
});
