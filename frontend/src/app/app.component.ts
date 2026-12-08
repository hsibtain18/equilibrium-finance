import { Component, OnInit, inject } from '@angular/core';
import { RouterOutlet } from '@angular/router';
import { IonApp } from '@ionic/angular/standalone';

import { CapacitorInitService } from './core/native/capacitor-init.service';
import { ThemeService } from './core/theme/theme.service';

@Component({
  selector: 'app-root',
  standalone: true,
  imports: [IonApp, RouterOutlet],
  template: `
    <ion-app>
      <router-outlet />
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

  ngOnInit(): void {
    void this.native.init();
  }
}
