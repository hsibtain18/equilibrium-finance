import { Injectable, computed, inject, signal } from '@angular/core';

import { ApiStatusService } from './api-status.service';
import { AiStatus } from './ledger.models';
import { LedgerService } from './ledger.service';

/** AI screens stay off until the model answers a status check, and whenever there is no connection. */
@Injectable({ providedIn: 'root' })
export class AiAvailabilityService {
  private readonly ledger = inject(LedgerService);
  private readonly net = inject(ApiStatusService);

  readonly status = signal<AiStatus | null>(null);
  readonly offline = this.net.offline.asReadonly();
  readonly reachable = computed(() => !this.net.offline() && this.status()?.llm_reachable === true);

  constructor() {
    this.refresh();
    // An app opened without a connection has to ask again once there is one.
    window.addEventListener('online', () => this.refresh());
  }

  refresh(): void {
    this.ledger.getAiStatus().subscribe({
      next: (status) => this.status.set(status),
      error: () =>
        this.status.set({
          enabled: false,
          llm_reachable: false,
          model: '',
          base_url: '',
          fallback_heuristic: false,
        }),
    });
  }
}
