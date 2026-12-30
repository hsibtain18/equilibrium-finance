import { inject } from '@angular/core';
import { CanActivateFn, Router } from '@angular/router';

import { AuthService } from '../auth/auth.service';
import { safeReturnUrl } from './return-url';

export const authGuard: CanActivateFn = (_route, state) => {
  const auth = inject(AuthService);
  const router = inject(Router);
  if (auth.isAuthenticated()) {
    // A password sign-up is not finished until the emailed code is entered.
    if (auth.currentUser()?.email_verified === false && !state?.url?.startsWith('/auth/verify')) {
      return router.createUrlTree(['/auth/verify']);
    }
    return true;
  }
  // Remember where they were going (for example a link from an email) and return there after sign-in.
  const wanted = safeReturnUrl(state?.url, '');
  const home = wanted === '' || wanted === '/home';
  return router.createUrlTree(['/auth/login'], home ? {} : { queryParams: { returnUrl: wanted } });
};

export const guestGuard: CanActivateFn = (route) => {
  const auth = inject(AuthService);
  const router = inject(Router);
  if (!auth.isAuthenticated()) {
    return true;
  }
  // An invite link opened by someone already signed in goes to the request waiting for them.
  if (route.queryParamMap.get('invite')) {
    return router.createUrlTree(['/friends/add']);
  }
  return router.createUrlTree(['/home']);
};
