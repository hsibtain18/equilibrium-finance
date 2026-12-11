import { Injectable, computed, inject, signal } from '@angular/core';

import { AiStatus } from './ledger.models';
import { LedgerService } from './ledger.service';

/** AI screens stay off until the local model answers a status check. */
@Injectable({ providedIn: 'root' })
export class AiAvailabilityService {
  private readonly ledger = inject(LedgerService);
  readonly status = signal<AiStatus | null>(null);
  readonly reachable = computed(() => this.status()?.llm_reachable === true);

  constructor() {
    this.refresh();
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
