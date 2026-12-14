import { TestBed } from '@angular/core/testing';
import { provideRouter } from '@angular/router';

import { AppComponent } from './app.component';
import { CapacitorInitService } from './core/native/capacitor-init.service';
import { LockService } from './core/lock/lock.service';
import { ThemeService } from './core/theme/theme.service';

describe('AppComponent', () => {
  beforeEach(async () => {
    await TestBed.configureTestingModule({
      imports: [AppComponent],
      providers: [
        provideRouter([]),
        { provide: LockService, useValue: { locked: () => false } },
        { provide: ThemeService, useValue: { mode: () => 'dark' } },
        { provide: CapacitorInitService, useValue: { init: () => Promise.resolve() } },
      ],
    }).compileComponents();
  });

  it('should create the app', () => {
    const fixture = TestBed.createComponent(AppComponent);
    const app = fixture.componentInstance;
    expect(app).toBeTruthy();
  });
});
