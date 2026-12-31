import { HttpInterceptorFn } from '@angular/common/http';
import { Injector, inject } from '@angular/core';
import { tap } from 'rxjs';

import { isSampleLock } from '../../shared/sample-banner/sample-banner.component';
import { isQuiet } from './sample-lock.context';
import { SampleLockService } from './sample-lock.service';

/** A safety net for screens with no check of their own: the server's refusal opens the same popup. */
export const sampleLockInterceptor: HttpInterceptorFn = (req, next) => {
  const injector = inject(Injector);
  return next(req).pipe(
    tap({
      error: (err) => {
        if (isSampleLock(err) && !isQuiet(req.context)) void injector.get(SampleLockService).explain();
      },
    }),
  );
};
