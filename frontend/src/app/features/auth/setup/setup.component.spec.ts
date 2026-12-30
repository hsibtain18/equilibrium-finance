import { provideHttpClient } from '@angular/common/http';
import { provideHttpClientTesting } from '@angular/common/http/testing';
import { TestBed } from '@angular/core/testing';
import { provideRouter } from '@angular/router';

import { SetupComponent } from './setup.component';

describe('SetupComponent', () => {
  beforeEach(() => {
    sessionStorage.clear();
    TestBed.configureTestingModule({
      imports: [SetupComponent],
      providers: [provideHttpClient(), provideHttpClientTesting(), provideRouter([])],
    });
  });
  afterEach(() => sessionStorage.clear());

  it('offers the three languages, each in its own script', () => {
    const fixture = TestBed.createComponent(SetupComponent);
    fixture.detectChanges();
    const names = [...fixture.nativeElement.querySelectorAll('.languages button')].map((b) => (b as HTMLElement).textContent?.trim());
    expect(names.length).toBe(3);
    expect(names).toContain('English');
  });

  it('keeps a tapped country when the page reloads for a new language', () => {
    TestBed.createComponent(SetupComponent).componentInstance.pickCountry('AE');
    expect(TestBed.createComponent(SetupComponent).componentInstance.country()).toBe('AE');
  });
});
