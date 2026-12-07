import { HttpClient } from '@angular/common/http';
import { Injectable, inject } from '@angular/core';
import { Observable } from 'rxjs';

import { AuthService } from '../auth/auth.service';
import { API_BASE_URL } from './api-config';
import { AccountPublic, HomeSummary } from './ledger.models';

export interface AccountCreatePayload {
  name: string;
  account_type: 'cash' | 'bank' | 'wallet' | 'credit';
  currency_code?: string;
  opening_balance?: number | string;
}

@Injectable({ providedIn: 'root' })
export class LedgerService {
  private readonly http = inject(HttpClient);
  private readonly auth = inject(AuthService);

  private authHeaders() {
    return { Authorization: `Bearer ${this.auth.getAccessToken()}` };
  }

  getHomeSummary(): Observable<HomeSummary> {
    return this.http.get<HomeSummary>(`${API_BASE_URL}/home/summary`, {
      headers: this.authHeaders(),
    });
  }

  listAccounts(): Observable<AccountPublic[]> {
    return this.http.get<AccountPublic[]>(`${API_BASE_URL}/accounts`, {
      headers: this.authHeaders(),
    });
  }

  createAccount(payload: AccountCreatePayload): Observable<AccountPublic> {
    return this.http.post<AccountPublic>(`${API_BASE_URL}/accounts`, payload, {
      headers: this.authHeaders(),
    });
  }
}
