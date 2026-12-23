import { HttpErrorResponse, HttpInterceptorFn } from '@angular/common/http';
import { inject } from '@angular/core';
import { catchError, switchMap, throwError } from 'rxjs';

import { AuthService } from './auth.service';

/**
 * Only a rejected session ends it. No signal, a timeout or a waking server (status 0, 5xx) must
 * not sign anyone out: logging out also deletes drafts that have not been sent yet.
 */
export function isSessionRejected(err: unknown): boolean {
  if (err instanceof HttpErrorResponse) return err.status === 401 || err.status === 403;
  return err instanceof Error && err.message === 'No refresh token';
}

export const authInterceptor: HttpInterceptorFn = (req, next) => {
  const auth = inject(AuthService);
  const token = auth.getAccessToken();
  const skipAuthHeader =
    req.url.includes('/auth/login') ||
    req.url.includes('/auth/refresh') ||
    req.url.includes('/auth/register');
  const authed =
    token && !skipAuthHeader
      ? req.clone({ setHeaders: { Authorization: `Bearer ${token}` } })
      : req;

  return next(authed).pipe(
    catchError((err: unknown) => {
      if (!(err instanceof HttpErrorResponse) || err.status !== 401) {
        return throwError(() => err);
      }
      if (
        req.url.includes('/auth/login') ||
        req.url.includes('/auth/refresh') ||
        req.url.includes('/auth/logout')
      ) {
        return throwError(() => err);
      }
      if (req.headers.has('X-Auth-Retry')) {
        auth.logout();
        return throwError(() => err);
      }
      return auth.refreshSession().pipe(
        catchError((refreshErr) => {
          if (isSessionRejected(refreshErr)) auth.logout();
          return throwError(() => refreshErr);
        }),
        // After the catch above, so an ordinary error from the repeated request is not read as a dead session.
        switchMap(() => {
          const nextToken = auth.getAccessToken();
          const retry = req.clone({
            setHeaders: {
              Authorization: `Bearer ${nextToken ?? ''}`,
              'X-Auth-Retry': '1',
            },
          });
          return next(retry).pipe(
            catchError((retryErr) => {
              if (retryErr instanceof HttpErrorResponse && retryErr.status === 401) auth.logout();
              return throwError(() => retryErr);
            }),
          );
        }),
      );
    }),
  );
};
