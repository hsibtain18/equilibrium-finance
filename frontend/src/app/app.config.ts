import { provideHttpClient, withInterceptors } from '@angular/common/http';
import { ApplicationConfig, LOCALE_ID, inject, provideAppInitializer, provideZoneChangeDetection } from '@angular/core';
import { provideRouter, withPreloading, PreloadAllModules } from '@angular/router';
import { provideIonicAngular } from '@ionic/angular/standalone';

import { cacheInterceptor } from './core/api/cache.interceptor';
import { retryInterceptor } from './core/api/retry.interceptor';
import { verifyGateInterceptor } from './core/auth/verify-gate.interceptor';
import { authInterceptor } from './core/auth/auth.interceptor';
import { language } from './core/i18n/t';
import { SecureStore } from './core/native/secure-store';
import { planLimitInterceptor } from './core/plan/plan-limit.interceptor';
import { sampleLockInterceptor } from './core/onboarding/sample-lock.interceptor';
import { offlineReadInterceptor } from './core/offline/offline-read.interceptor';
import { routes } from './app.routes';

export const appConfig: ApplicationConfig = {
  providers: [
    // Dates in the app's language.
    { provide: LOCALE_ID, useFactory: () => (language() === 'en' ? 'en-US' : language()) },
    // Before anything asks who is signed in.
    provideAppInitializer(() => inject(SecureStore).load()),
    provideIonicAngular({
      mode: 'md',
      animated: false,
      swipeBackEnabled: false,
    }),
    provideZoneChangeDetection({ eventCoalescing: true }),
    provideRouter(routes, withPreloading(PreloadAllModules)),
    provideHttpClient(withInterceptors([sampleLockInterceptor, planLimitInterceptor, offlineReadInterceptor, cacheInterceptor, authInterceptor, retryInterceptor, verifyGateInterceptor])),
  ],
};
