import { HttpErrorResponse, HttpInterceptorFn } from '@angular/common/http';
import { inject } from '@angular/core';
import { catchError, switchMap, throwError } from 'rxjs';

import { AuthService } from './auth.service';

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
        switchMap(() => {
          const nextToken = auth.getAccessToken();
          const retry = req.clone({
            setHeaders: {
              Authorization: `Bearer ${nextToken ?? ''}`,
              'X-Auth-Retry': '1',
            },
          });
          return next(retry);
        }),
        catchError((refreshErr) => {
          auth.logout();
          return throwError(() => refreshErr);
        }),
      );
    }),
  );
};
