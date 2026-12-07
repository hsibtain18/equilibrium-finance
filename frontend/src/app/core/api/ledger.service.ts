import { HttpClient } from '@angular/common/http';
import { Injectable, inject } from '@angular/core';
import { Observable } from 'rxjs';

import { AuthService } from '../auth/auth.service';
import { API_BASE_URL } from './api-config';
import { AccountPublic, CategoryPublic, HomeSummary, TransactionPublic } from './ledger.models';

export interface AccountCreatePayload {
  name: string;
  account_type: 'cash' | 'bank' | 'wallet' | 'credit';
  currency_code?: string;
  opening_balance?: number | string;
}

export interface ExpenseCreatePayload {
  account_id: string;
  category_id?: string | null;
  amount: number | string;
  occurred_on: string;
  note?: string | null;
  merchant?: string | null;
}

export interface TransactionCreatePayload extends ExpenseCreatePayload {
  txn_type: 'expense' | 'income';
}

export interface CategoryCreatePayload {
  name: string;
  kind: 'expense' | 'income';
  icon?: string | null;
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

  listCategories(kind?: string): Observable<CategoryPublic[]> {
    const params = kind ? `?kind=${encodeURIComponent(kind)}` : '';
    return this.http.get<CategoryPublic[]>(`${API_BASE_URL}/categories${params}`, {
      headers: this.authHeaders(),
    });
  }

  createExpense(payload: ExpenseCreatePayload): Observable<TransactionPublic> {
    return this.http.post<TransactionPublic>(`${API_BASE_URL}/transactions/expenses`, payload, {
      headers: this.authHeaders(),
    });
  }

  createTransaction(payload: TransactionCreatePayload): Observable<TransactionPublic> {
    return this.http.post<TransactionPublic>(`${API_BASE_URL}/transactions`, payload, {
      headers: this.authHeaders(),
    });
  }

  createCategory(payload: CategoryCreatePayload): Observable<CategoryPublic> {
    return this.http.post<CategoryPublic>(`${API_BASE_URL}/categories`, payload, {
      headers: this.authHeaders(),
    });
  }
}
