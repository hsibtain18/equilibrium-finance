import { HttpErrorResponse, HttpInterceptorFn } from '@angular/common/http';
import { Injector, inject } from '@angular/core';
import { tap } from 'rxjs';

import { fromServer } from '../i18n/server-text';
import { PlanService } from './plan.service';

/** The server answers 402 when the free plan has no room for one more. Say so in a popup. */
export const planLimitInterceptor: HttpInterceptorFn = (req, next) => {
  const injector = inject(Injector);
  return next(req).pipe(
    tap({
      error: (err: HttpErrorResponse) => {
        const detail = err.status === 402 ? err.error?.detail : null;
        if (typeof detail === 'string') void injector.get(PlanService).explain(fromServer(detail));
      },
    }),
  );
};
