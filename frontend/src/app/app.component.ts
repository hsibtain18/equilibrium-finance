import { Component, OnInit, inject } from '@angular/core';
import { RouterOutlet } from '@angular/router';
import { IonApp } from '@ionic/angular/standalone';

import { CapacitorInitService } from './core/native/capacitor-init.service';
import { LockService } from './core/lock/lock.service';
import { ThemeService } from './core/theme/theme.service';
import { LockScreenComponent } from './shared/lock-screen/lock-screen.component';
import { CalcPadComponent } from './shared/money/calc-pad.component';

@Component({
  selector: 'app-root',
  standalone: true,
  imports: [IonApp, RouterOutlet, LockScreenComponent, CalcPadComponent],
  template: `
    <ion-app [attr.inert]="lock.locked() ? '' : null" [attr.aria-hidden]="lock.locked() ? 'true' : null">
      <router-outlet />
    </ion-app>
    <app-calc-pad />
    @if (lock.locked()) {
      <app-lock-screen />
    }
  `,
  styles: [
    `
      :host {
        display: block;
        min-height: 100dvh;
      }
    `,
  ],
})
export class AppComponent implements OnInit {
  // Boots theme CSS vars on first paint.
  private readonly theme = inject(ThemeService);
  private readonly native = inject(CapacitorInitService);
  protected readonly lock = inject(LockService);

  ngOnInit(): void {
    void this.native.init();
    this.keepFocusedFieldVisible();
  }

  /** On touch devices the on-screen keyboard covers the lower half; bring the focused field into view. */
  private keepFocusedFieldVisible(): void {
    if (!window.matchMedia('(pointer: coarse)').matches) return;
    document.addEventListener('focusin', (e) => {
      const el = e.target as HTMLElement | null;
      if (!el?.matches?.('input, textarea, select')) return;
      setTimeout(() => el.scrollIntoView({ block: 'center', behavior: 'smooth' }), 300);
    });
  }
}
