import { HttpErrorResponse, HttpInterceptorFn } from '@angular/common/http';
import { inject } from '@angular/core';
import { Router } from '@angular/router';
import { tap } from 'rxjs';

/** The server's words for an account whose email code has not been entered yet. */
export const UNVERIFIED_MESSAGE = 'Enter the code we emailed you to finish signing up.';

/** Covers a restart mid sign-up, when the app holds a session but has not loaded the profile yet. */
export const verifyGateInterceptor: HttpInterceptorFn = (req, next) => {
  const router = inject(Router);
  return next(req).pipe(
    tap({
      error: (err: unknown) => {
        if (!(err instanceof HttpErrorResponse) || err.status !== 403) return;
        if (err.error?.detail !== UNVERIFIED_MESSAGE || router.url.startsWith('/auth/')) return;
        void router.navigate(['/auth/verify'], { queryParams: { returnUrl: router.url } });
      },
    }),
  );
};
