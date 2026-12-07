import { HttpClient } from '@angular/common/http';
import { Injectable, inject } from '@angular/core';
import { Observable } from 'rxjs';

import { AuthService } from '../auth/auth.service';
import { API_BASE_URL } from './api-config';
import { HomeSummary } from './ledger.models';

@Injectable({ providedIn: 'root' })
export class LedgerService {
  private readonly http = inject(HttpClient);
  private readonly auth = inject(AuthService);

  getHomeSummary(): Observable<HomeSummary> {
    return this.http.get<HomeSummary>(`${API_BASE_URL}/home/summary`, {
      headers: { Authorization: `Bearer ${this.auth.getAccessToken()}` },
    });
  }
}
