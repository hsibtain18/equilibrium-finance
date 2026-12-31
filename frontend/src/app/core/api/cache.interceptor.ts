import { HttpEvent, HttpInterceptorFn, HttpResponse } from '@angular/common/http';
import { inject } from '@angular/core';
import { Observable, finalize, of, shareReplay, tap } from 'rxjs';

import { AuthService } from '../auth/auth.service';

const TTL_MS = 30_000;
const CACHEABLE = /\/api\/v1\/(accounts|categories|people|groups|settings|budgets|savings|onboarding\/status|auth\/countries)(\?.*)?$/;

type Entry = { expires: number; response?: HttpResponse<unknown>; inflight?: Observable<HttpEvent<unknown>> };
const store = new Map<string, Entry>();

export function clearApiCache(): void {
  store.clear();
}

/**
 * Short-lived cache for lists most screens load on entry. Any write clears it, so
 * a screen never shows data older than the user's own last change.
 */
export const cacheInterceptor: HttpInterceptorFn = (req, next) => {
  if (req.method !== 'GET') {
    // Cleared before the caller hears the answer: screens reload from inside that callback.
    // `finalize` alone runs after it, and they were handed what was there before the write.
    return next(req).pipe(
      tap({
        next: (event) => {
          if (event instanceof HttpResponse) clearApiCache();
        },
        error: clearApiCache,
      }),
      finalize(clearApiCache),
    );
  }
  if (!CACHEABLE.test(req.urlWithParams)) return next(req);

  const key = `${inject(AuthService).getAccessToken() ?? ''}|${req.urlWithParams}`;
  const hit = store.get(key);
  const now = Date.now();
  if (hit && hit.expires > now) {
    if (hit.response) return of(hit.response.clone());
    if (hit.inflight) return hit.inflight;
  }

  const entry: Entry = { expires: now + TTL_MS };
  entry.inflight = next(req).pipe(
    tap({
      next: (event) => {
        if (event instanceof HttpResponse && store.get(key) === entry) entry.response = event;
      },
      error: () => {
        if (store.get(key) === entry) store.delete(key);
      },
    }),
    finalize(() => (entry.inflight = undefined)),
    shareReplay({ bufferSize: 1, refCount: false }),
  );
  store.set(key, entry);
  return entry.inflight;
};
