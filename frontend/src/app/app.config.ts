import { provideHttpClient, withInterceptors } from '@angular/common/http';
import { ApplicationConfig, provideZoneChangeDetection } from '@angular/core';
import { provideRouter, withPreloading, PreloadAllModules } from '@angular/router';
import { provideIonicAngular } from '@ionic/angular/standalone';

import { cacheInterceptor } from './core/api/cache.interceptor';
import { retryInterceptor } from './core/api/retry.interceptor';
import { authInterceptor } from './core/auth/auth.interceptor';
import { offlineReadInterceptor } from './core/offline/offline-read.interceptor';
import { routes } from './app.routes';

export const appConfig: ApplicationConfig = {
  providers: [
    provideIonicAngular({
      mode: 'md',
      animated: false,
      swipeBackEnabled: false,
    }),
    provideZoneChangeDetection({ eventCoalescing: true }),
    provideRouter(routes, withPreloading(PreloadAllModules)),
    provideHttpClient(withInterceptors([offlineReadInterceptor, cacheInterceptor, authInterceptor, retryInterceptor])),
  ],
};
