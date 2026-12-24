import { HttpErrorResponse, HttpInterceptorFn, HttpResponse } from '@angular/common/http';
import { inject } from '@angular/core';
import { catchError, of, tap, throwError } from 'rxjs';

import { API_BASE_URL } from '../api/api-config';
import { ApiStatusService } from '../api/api-status.service';
import { AuthService } from '../auth/auth.service';
import { readSaved, writeSaved } from './saved-copy';

/** Reads worth keeping on the phone: what the screens need to show and to add an entry. */
const KEEP =
  /^\/(auth\/(me|countries)|accounts|categories|settings|budgets|savings|onboarding\/status|home\/summary|ious(\/recorded-by-friends)?|transactions\/quick-defaults|reports\/monthly|recurring|friends\/requests|ai\/nudges|(groups|people)(\/[^/]+)*)$/;
/** Writes that cannot add or change a transaction. Any other write makes the month log out of date. */
const LEAVES_LEDGER = /^\/(auth|push|notifications)\//;
const UNREACHABLE = new Set([0, 502, 503, 504]);

/** Network first. Without a connection, answer from the copy saved on the phone. */
export const offlineReadInterceptor: HttpInterceptorFn = (req, next) => {
  if (!req.url.startsWith(API_BASE_URL)) return next(req);
  const path = req.urlWithParams.slice(API_BASE_URL.length);
  const route = path.split('?')[0];
  const status = inject(ApiStatusService);

  if (req.method !== 'GET') {
    return next(req).pipe(
      tap((e) => {
        if (e instanceof HttpResponse && !LEAVES_LEDGER.test(route)) status.ledgerWritten.next();
      }),
    );
  }

  const userId = inject(AuthService).getUserId();
  if (!userId || !KEEP.test(route)) return next(req);

  const serve = (body: unknown) => {
    status.usingSaved.set(true);
    return of(new HttpResponse({ status: 200, body, url: req.urlWithParams }));
  };
  if (!navigator.onLine) {
    const saved = readSaved(userId, path);
    if (saved !== undefined) return serve(saved);
  }
  return next(req).pipe(
    tap((e) => {
      if (e instanceof HttpResponse) {
        writeSaved(userId, path, e.body);
        status.usingSaved.set(false);
      }
    }),
    catchError((err: unknown) => {
      if (err instanceof HttpErrorResponse && UNREACHABLE.has(err.status)) {
        const saved = readSaved(userId, path);
        if (saved !== undefined) return serve(saved);
      }
      return throwError(() => err);
    }),
  );
};
