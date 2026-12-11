import { HttpErrorResponse, HttpInterceptorFn, HttpResponse } from '@angular/common/http';
import { inject } from '@angular/core';
import { retry, tap, throwError, timer } from 'rxjs';

import { ApiStatusService } from './api-status.service';

const TRANSIENT = new Set([0, 502, 503, 504]);
const RETRIES = 2;

function isTransient(err: unknown): boolean {
  return err instanceof HttpErrorResponse && TRANSIENT.has(err.status);
}

/**
 * Reads (GET) are retried on network blips and gateway errors, then reported to
 * ApiStatusService so the shell can offer a Retry. Writes are never retried here:
 * repeating a POST could create the same expense twice.
 */
export const retryInterceptor: HttpInterceptorFn = (req, next) => {
  const status = inject(ApiStatusService);
  if (req.method !== 'GET' || req.url.includes('/auth/')) return next(req);

  return next(req).pipe(
    retry({
      count: RETRIES,
      delay: (err, attempt) => (isTransient(err) ? timer(350 * attempt * attempt) : throwError(() => err)),
    }),
    tap({
      next: (event) => {
        if (event instanceof HttpResponse) status.reportOk();
      },
      error: (err) => {
        if (isTransient(err) || (err instanceof HttpErrorResponse && err.status >= 500)) status.reportFailure();
      },
    }),
  );
};
