import { DestroyRef, Injectable, inject, signal } from '@angular/core';
import { Subject } from 'rxjs';
import { fromServer } from '../i18n/server-text';
import { t } from '../i18n/t';

/** App-wide connection health, shown by the shell as a banner with a Retry button. */
@Injectable({ providedIn: 'root' })
export class ApiStatusService {
  /** Browser reports no network at all. */
  readonly offline = signal(typeof navigator !== 'undefined' && navigator.onLine === false);
  /** A data load failed even after retrying (server down, timeout, 5xx). */
  readonly loadFailed = signal(false);
  /** What is on screen came from the copy saved on this phone. */
  readonly usingSaved = signal(false);
  /** A write reached the server, so saved transaction data is out of date. */
  readonly ledgerWritten = new Subject<void>();

  constructor() {
    if (typeof window === 'undefined') return;
    const online = () => this.offline.set(false);
    const offline = () => this.offline.set(true);
    window.addEventListener('online', online);
    window.addEventListener('offline', offline);
    inject(DestroyRef).onDestroy(() => {
      window.removeEventListener('online', online);
      window.removeEventListener('offline', offline);
    });
  }

  reportFailure(): void {
    this.loadFailed.set(true);
  }

  reportOk(): void {
    if (this.loadFailed()) this.loadFailed.set(false);
    if (this.offline()) this.offline.set(false);
  }

  dismiss(): void {
    this.loadFailed.set(false);
  }
}

/** Turn an API error into one readable sentence (FastAPI sends strings or validation lists). */
export function apiErrorMessage(err: unknown, fallback: string): string {
  const e = err as { status?: number; error?: { detail?: unknown } } | null;
  if (e?.status === 0) return t("Can't reach the server. Check your connection and try again.");
  const detail = e?.error?.detail;
  if (typeof detail === 'string' && detail.trim()) return fromServer(detail);
  if (Array.isArray(detail) && detail.length) {
    const first = detail[0] as { msg?: string; loc?: unknown[] };
    const field = Array.isArray(first?.loc) ? String(first.loc[first.loc.length - 1] ?? '') : '';
    if (first?.msg) return field && field !== 'body' ? `${field.replace(/_/g, ' ')}: ${first.msg}` : first.msg;
  }
  if (e?.status && e.status >= 500) return t('Something went wrong on our side. Please try again.');
  return fallback;
}
