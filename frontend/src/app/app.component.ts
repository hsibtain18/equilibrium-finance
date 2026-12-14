import { Component, OnInit, inject } from '@angular/core';
import { RouterOutlet } from '@angular/router';
import { IonApp } from '@ionic/angular/standalone';

import { CapacitorInitService } from './core/native/capacitor-init.service';
import { LockService } from './core/lock/lock.service';
import { ThemeService } from './core/theme/theme.service';
import { LockScreenComponent } from './shared/lock-screen/lock-screen.component';

@Component({
  selector: 'app-root',
  standalone: true,
  imports: [IonApp, RouterOutlet, LockScreenComponent],
  template: `
    <ion-app>
      <router-outlet />
      @if (lock.locked()) {
        <app-lock-screen />
      }
    </ion-app>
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
  }
}
