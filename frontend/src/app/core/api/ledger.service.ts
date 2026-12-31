import { HttpClient, HttpEvent, HttpParams } from '@angular/common/http';
import { Injectable, inject } from '@angular/core';
import { Observable, Subject, catchError, of, tap } from 'rxjs';

import { AuthService } from '../auth/auth.service';
import { quietSampleLock } from '../onboarding/sample-lock.context';
import { API_BASE_URL } from './api-config';
import {
  AccountPublic,
  AiQuota,
  PlanStatus,
  AiStatus,
  AskResponse,
  PlanAction,
  PlanApplyResponse,
  PlanResponse,
  SampleQuery,
  BudgetPublic,
  MonthlyReport,
  RangeReport,
  CategoryMatch,
  CategoryPublic,
  FriendRecordedDebt,
  FriendRequestPublic,
  FriendRequestResult,
  FriendRequestsResponse,
  FriendSearchResult,
  GroupDetailPublic,
  GroupPublic,
  HomeSummary,
  InvitePublic,
  IouPublic,
  MerchantMemoryPublic,
  MerchantSuggestion,
  NotificationPublic,
  NudgePublic,
  OfflineDraftPublic,
  OnboardingStatus,
  ParseExpenseResponse,
  PersonHistory,
  PersonPublic,
  QuickDefaults,
  RecurringPublic,
  RecurringRunResult,
  SavingsPublic,
  SettingsPublic,
  ReminderPreview,
  ReminderResult,
  SplitLine,
  StatementImportBody,
  StatementImportPublic,
  StatementPreview,
  TransactionEditPublic,
  TransactionPublic,
} from './ledger.models';

export interface AccountCreatePayload {
  name: string;
  account_type: 'cash' | 'bank' | 'wallet' | 'credit';
  currency_code?: string;
  opening_balance?: number | string;
}

export interface ExpenseCreatePayload {
  /** Same value on every resend of one entry, so the server saves it once. */
  client_key?: string;
  account_id: string;
  category_id?: string | null;
  amount: number | string;
  occurred_on: string;
  note?: string | null;
  merchant?: string | null;
}

export interface RichExpensePayload extends ExpenseCreatePayload {
  tags?: string | null;
  receipt_url?: string | null;
  group_id?: string | null;
  split_mode?: 'equal' | 'exact' | 'percent' | 'shares';
  payer_person_ids?: string[];
  splits?: {
    person_id?: string | null;
    user_id?: string | null;
    amount?: number | string | null;
    percent?: number | string | null;
    shares?: number;
    is_payer?: boolean;
    paid_amount?: number;
  }[];
}

export interface TransactionCreatePayload extends ExpenseCreatePayload {
  txn_type: 'expense' | 'income';
}

export interface CategoryCreatePayload {
  name: string;
  kind: 'expense' | 'income';
  icon?: string | null;
}

/** The account password, or the email for Google-only sign-in. */
export interface IdentityProof {
  password?: string;
  email?: string;
}

export interface TransferPayload {
  /** Same value on every resend of one entry, so the server saves it once. */
  client_key?: string;
  from_account_id: string;
  to_account_id: string;
  amount: number | string;
  occurred_on: string;
  note?: string | null;
}

export interface TxnSearchParams {
  q?: string;
  txn_type?: string;
  account_id?: string;
  category_id?: string;
  tag?: string;
  date_from?: string;
  date_to?: string;
  min_amount?: number | string;
  max_amount?: number | string;
  limit?: number;
  offset?: number;
}

export const HOME_CACHE_PREFIX = 'eq.home.';

@Injectable({ providedIn: 'root' })
export class LedgerService {
  private readonly http = inject(HttpClient);
  private readonly auth = inject(AuthService);

  /** Emits after a write made outside the page that shows the data (e.g. the quick-add sheet). */
  readonly changed = new Subject<void>();

  /** The sample ledger was just removed: a screen still showing it should drop it at once. */
  readonly sampleCleared = new Subject<OnboardingStatus>();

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

  searchMerchants(q: string): Observable<MerchantSuggestion[]> {
    return this.http.get<MerchantSuggestion[]>(`${API_BASE_URL}/merchants/search`, {
      headers: this.authHeaders(),
      params: new HttpParams().set('q', q),
    });
  }

  matchCategory(merchant: string): Observable<CategoryMatch> {
    return this.http.get<CategoryMatch>(`${API_BASE_URL}/merchants/match`, {
      headers: this.authHeaders(),
      params: new HttpParams().set('merchant', merchant),
    });
  }

  getQuickDefaults(): Observable<QuickDefaults> {
    return this.http.get<QuickDefaults>(`${API_BASE_URL}/transactions/quick-defaults`, {
      headers: this.authHeaders(),
    });
  }

  createExpense(payload: ExpenseCreatePayload): Observable<TransactionPublic> {
    return this.http.post<TransactionPublic>(`${API_BASE_URL}/transactions/expenses`, payload, {
      headers: this.authHeaders(),
    });
  }

  createRichExpense(payload: RichExpensePayload): Observable<TransactionPublic> {
    return this.http.post<TransactionPublic>(`${API_BASE_URL}/transactions/expenses/rich`, payload, {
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

  createTransfer(payload: TransferPayload): Observable<TransactionPublic> {
    return this.http.post<TransactionPublic>(`${API_BASE_URL}/transfers`, payload, {
      headers: this.authHeaders(),
    });
  }

  listTransactions(params: TxnSearchParams = {}): Observable<TransactionPublic[]> {
    return this.http.get<TransactionPublic[]>(`${API_BASE_URL}/transactions`, {
      headers: this.authHeaders(),
      params: this.searchParams(params),
    });
  }

  /** Count and net flow over every match, not only the rows loaded so far. */
  transactionTotals(params: TxnSearchParams = {}): Observable<{ count: number; net: number | string }> {
    return this.http.get<{ count: number; net: number | string }>(`${API_BASE_URL}/transactions/totals`, {
      headers: this.authHeaders(),
      params: this.searchParams(params),
    });
  }

  private searchParams(params: TxnSearchParams): HttpParams {
    let httpParams = new HttpParams();
    Object.entries(params).forEach(([key, value]) => {
      if (value !== undefined && value !== null && value !== '') {
        httpParams = httpParams.set(key, String(value));
      }
    });
    return httpParams;
  }

  getTransaction(id: string): Observable<TransactionPublic> {
    return this.http.get<TransactionPublic>(`${API_BASE_URL}/transactions/${id}`, {
      headers: this.authHeaders(),
    });
  }

  monthlyReport(year: number, month: number): Observable<MonthlyReport> {
    return this.http.get<MonthlyReport>(`${API_BASE_URL}/reports/monthly`, {
      headers: this.authHeaders(),
      params: new HttpParams().set('year', year).set('month', month),
    });
  }

  rangeReport(dateFrom: string, dateTo: string): Observable<RangeReport> {
    return this.http.get<RangeReport>(`${API_BASE_URL}/reports/range`, {
      headers: this.authHeaders(),
      params: new HttpParams().set('date_from', dateFrom).set('date_to', dateTo),
    });
  }

  exportCsv(): Observable<Blob> {
    return this.http.get(`${API_BASE_URL}/transactions/export.csv`, {
      headers: this.authHeaders(),
      responseType: 'blob',
    });
  }

  updateTransaction(
    id: string,
    payload: Partial<{
      note: string;
      merchant: string;
      tags: string;
      receipt_url: string;
      amount: number | string;
      occurred_on: string;
      account_id: string;
      /** null clears it. */
      category_id: string | null;
      group_id: string | null;
      split_mode: string;
      /** The whole new split; an empty list stops splitting, leaving it out keeps it. */
      splits: RichExpensePayload['splits'];
    }>,
  ): Observable<TransactionPublic> {
    return this.http.patch<TransactionPublic>(`${API_BASE_URL}/transactions/${id}`, payload, {
      headers: this.authHeaders(),
    });
  }

  deleteTransaction(id: string): Observable<void> {
    return this.http.delete<void>(`${API_BASE_URL}/transactions/${id}`, {
      headers: this.authHeaders(),
    });
  }

  uploadReceipt(id: string, file: File): Observable<TransactionPublic> {
    const form = new FormData();
    form.append('file', file, file.name);
    return this.http.post<TransactionPublic>(`${API_BASE_URL}/transactions/${id}/receipt`, form, {
      headers: this.authHeaders(),
    });
  }

  /** Uploaded receipts need the sign-in, so they are fetched rather than linked to. */
  getReceipt(path: string): Observable<Blob> {
    return this.http.get(this.receiptAbsoluteUrl(path)!, {
      headers: this.authHeaders(),
      responseType: 'blob',
    });
  }

  listEdits(id: string): Observable<TransactionEditPublic[]> {
    return this.http.get<TransactionEditPublic[]>(`${API_BASE_URL}/transactions/${id}/edits`, {
      headers: this.authHeaders(),
    });
  }

  receiptAbsoluteUrl(path: string | null | undefined): string | null {
    if (!path) return null;
    if (path.startsWith('http')) return path;
    const origin = API_BASE_URL.replace(/\/api\/v1\/?$/, '');
    return `${origin}${path}`;
  }

  listPeople(): Observable<PersonPublic[]> {
    return this.http.get<PersonPublic[]>(`${API_BASE_URL}/people`, { headers: this.authHeaders() });
  }

  createPerson(payload: {
    display_name: string;
    email?: string | null;
    phone?: string | null;
    invite?: boolean;
  }): Observable<PersonPublic> {
    return this.http.post<PersonPublic>(`${API_BASE_URL}/people`, payload, {
      headers: this.authHeaders(),
    });
  }

  /** Open bills they owe you, as a list and a WhatsApp message. Sends nothing. */
  getReminder(id: string): Observable<ReminderPreview> {
    return this.http.get<ReminderPreview>(`${API_BASE_URL}/people/${id}/reminder`, {
      headers: this.authHeaders(),
    });
  }

  /** Notify a friend on the app and email them. Once per 24 hours per friend. */
  remindPerson(id: string): Observable<ReminderResult> {
    return this.http.post<ReminderResult>(`${API_BASE_URL}/people/${id}/remind`, {}, {
      headers: this.authHeaders(),
    });
  }

  getPersonHistory(id: string): Observable<PersonHistory> {
    return this.http.get<PersonHistory>(`${API_BASE_URL}/people/${id}/history`, {
      headers: this.authHeaders(),
    });
  }

  /** Pay (or collect) across all open IOUs with one person, oldest first. */
  settleWithPerson(
    id: string,
    amount: number | string,
    direction: 'they_owe' | 'i_owe',
    note?: string,
  ): Observable<PersonHistory> {
    return this.http.post<PersonHistory>(
      `${API_BASE_URL}/people/${id}/settle`,
      { amount, direction, note },
      { headers: this.authHeaders() },
    );
  }

  listSplits(txnId: string): Observable<SplitLine[]> {
    return this.http.get<SplitLine[]>(`${API_BASE_URL}/transactions/${txnId}/splits`, {
      headers: this.authHeaders(),
    });
  }

  listIous(): Observable<IouPublic[]> {
    return this.http.get<IouPublic[]>(`${API_BASE_URL}/ious`, { headers: this.authHeaders() });
  }

  /** Debts friends recorded against you. Extra information, so a failure just means none are shown. */
  listFriendRecordedDebts(): Observable<FriendRecordedDebt[]> {
    return this.http
      .get<FriendRecordedDebt[]>(`${API_BASE_URL}/ious/recorded-by-friends`, { headers: this.authHeaders() })
      .pipe(catchError(() => of([] as FriendRecordedDebt[])));
  }

  createIou(payload: {
    person_id: string;
    direction: 'they_owe' | 'i_owe';
    amount: number | string;
    note?: string | null;
  }): Observable<IouPublic> {
    return this.http.post<IouPublic>(`${API_BASE_URL}/ious`, payload, {
      headers: this.authHeaders(),
    });
  }

  settleIou(id: string, amount: number | string, note?: string): Observable<IouPublic> {
    return this.http.post<IouPublic>(
      `${API_BASE_URL}/ious/${id}/settle`,
      { amount, note },
      { headers: this.authHeaders() },
    );
  }

  listGroups(): Observable<GroupPublic[]> {
    return this.http.get<GroupPublic[]>(`${API_BASE_URL}/groups`, { headers: this.authHeaders() });
  }

  createGroup(payload: {
    name: string;
    group_type?: string;
    member_person_ids?: string[];
  }): Observable<GroupPublic> {
    return this.http.post<GroupPublic>(`${API_BASE_URL}/groups`, payload, {
      headers: this.authHeaders(),
    });
  }

  getGroupDetail(id: string): Observable<GroupDetailPublic> {
    return this.http.get<GroupDetailPublic>(`${API_BASE_URL}/groups/${id}`, {
      headers: this.authHeaders(),
    });
  }

  settleGroup(id: string, note?: string | null): Observable<GroupDetailPublic> {
    return this.http.post<GroupDetailPublic>(
      `${API_BASE_URL}/groups/${id}/settle`,
      { note: note ?? null },
      { headers: this.authHeaders() },
    );
  }

  getSettings(): Observable<SettingsPublic> {
    return this.http.get<SettingsPublic>(`${API_BASE_URL}/settings`, {
      headers: this.authHeaders(),
    });
  }

  updateSettings(
    payload: Partial<{
      hide_balances: boolean;
      display_name: string;
      phone: string;
      city: string;
    }>,
  ): Observable<SettingsPublic> {
    return this.http.patch<SettingsPublic>(`${API_BASE_URL}/settings`, payload, {
      headers: this.authHeaders(),
    });
  }

  listInvites(): Observable<InvitePublic[]> {
    return this.http.get<InvitePublic[]>(`${API_BASE_URL}/invites`, {
      headers: this.authHeaders(),
    });
  }

  invitePerson(personId: string): Observable<InvitePublic> {
    return this.http.post<InvitePublic>(
      `${API_BASE_URL}/people/${personId}/invite`,
      {},
      { headers: this.authHeaders() },
    );
  }

  listBudgets(year?: number, month?: number): Observable<BudgetPublic[]> {
    let params = new HttpParams();
    if (year) params = params.set('year', year);
    if (month) params = params.set('month', month);
    return this.http.get<BudgetPublic[]>(`${API_BASE_URL}/budgets`, {
      headers: this.authHeaders(),
      params,
    });
  }

  createBudget(payload: {
    category_id: string;
    year: number;
    month: number;
    limit_amount: number | string;
  }): Observable<BudgetPublic> {
    return this.http.post<BudgetPublic>(`${API_BASE_URL}/budgets`, payload, {
      headers: this.authHeaders(),
    });
  }

  listSavings(): Observable<SavingsPublic[]> {
    return this.http.get<SavingsPublic[]>(`${API_BASE_URL}/savings`, {
      headers: this.authHeaders(),
    });
  }

  createSavings(payload: {
    name: string;
    target_amount: number | string;
    current_amount?: number | string;
  }): Observable<SavingsPublic> {
    return this.http.post<SavingsPublic>(`${API_BASE_URL}/savings`, payload, {
      headers: this.authHeaders(),
    });
  }

  contributeSavings(id: string, amount: number | string): Observable<SavingsPublic> {
    return this.http.post<SavingsPublic>(
      `${API_BASE_URL}/savings/${id}/contribute`,
      { amount },
      { headers: this.authHeaders() },
    );
  }

  withdrawSavings(id: string, amount: number | string): Observable<SavingsPublic> {
    return this.http.post<SavingsPublic>(
      `${API_BASE_URL}/savings/${id}/withdraw`,
      { amount },
      { headers: this.authHeaders() },
    );
  }

  updateSavings(
    id: string,
    patch: { name?: string; target_amount?: number | string },
  ): Observable<SavingsPublic> {
    return this.http.patch<SavingsPublic>(`${API_BASE_URL}/savings/${id}`, patch, {
      headers: this.authHeaders(),
    });
  }

  deleteSavings(id: string): Observable<void> {
    return this.http.delete<void>(`${API_BASE_URL}/savings/${id}`, { headers: this.authHeaders() });
  }

  listRecurring(): Observable<RecurringPublic[]> {
    return this.http.get<RecurringPublic[]>(`${API_BASE_URL}/recurring`, {
      headers: this.authHeaders(),
    });
  }

  createRecurring(payload: {
    account_id: string;
    category_id?: string | null;
    txn_type?: 'expense' | 'income';
    amount: number | string;
    note?: string | null;
    merchant?: string | null;
    frequency: 'daily' | 'weekly' | 'monthly' | 'yearly';
    interval?: number;
    start_on: string;
    end_on?: string | null;
  }): Observable<RecurringPublic> {
    return this.http.post<RecurringPublic>(`${API_BASE_URL}/recurring`, payload, {
      headers: this.authHeaders(),
    });
  }

  updateRecurring(
    id: string,
    payload: Partial<{
      account_id: string;
      category_id: string | null;
      amount: number | string;
      note: string | null;
      merchant: string | null;
      frequency: 'daily' | 'weekly' | 'monthly' | 'yearly';
      interval: number;
      end_on: string | null;
      is_active: boolean;
    }>,
  ): Observable<RecurringPublic> {
    return this.http.patch<RecurringPublic>(`${API_BASE_URL}/recurring/${id}`, payload, {
      headers: this.authHeaders(),
    });
  }

  deleteRecurring(id: string): Observable<void> {
    return this.http.delete<void>(`${API_BASE_URL}/recurring/${id}`, {
      headers: this.authHeaders(),
    });
  }

  runDueRecurring(asOf?: string): Observable<RecurringRunResult> {
    let params = new HttpParams();
    if (asOf) params = params.set('as_of', asOf);
    return this.http.post<RecurringRunResult>(
      `${API_BASE_URL}/recurring/run-due`,
      {},
      { headers: this.authHeaders(), params },
    );
  }

  listNotifications(): Observable<NotificationPublic[]> {
    return this.http.get<NotificationPublic[]>(`${API_BASE_URL}/notifications`, {
      headers: this.authHeaders(),
    });
  }

  markNotificationRead(id: string): Observable<NotificationPublic> {
    return this.http.post<NotificationPublic>(
      `${API_BASE_URL}/notifications/${id}/read`,
      {},
      { headers: this.authHeaders() },
    );
  }

  queueOfflineDraft(payload_json: string): Observable<OfflineDraftPublic> {
    return this.http.post<OfflineDraftPublic>(
      `${API_BASE_URL}/offline-drafts`,
      { payload_json },
      { headers: this.authHeaders() },
    );
  }

  listOfflineDrafts(): Observable<OfflineDraftPublic[]> {
    return this.http.get<OfflineDraftPublic[]>(`${API_BASE_URL}/offline-drafts`, {
      headers: this.authHeaders(),
    });
  }

  pushOfflineDrafts(): Observable<{ pushed: number; total: number }> {
    return this.http.post<{ pushed: number; total: number }>(
      `${API_BASE_URL}/offline-drafts/push`,
      {},
      { headers: this.authHeaders(), context: quietSampleLock() },
    );
  }

  getAiStatus(): Observable<AiStatus> {
    return this.http.get<AiStatus>(`${API_BASE_URL}/ai/status`, {
      headers: this.authHeaders(),
    });
  }

  parseExpenseText(text: string): Observable<ParseExpenseResponse> {
    return this.http.post<ParseExpenseResponse>(
      `${API_BASE_URL}/ai/parse`,
      { text },
      { headers: this.authHeaders() },
    );
  }

  searchFriendByEmail(email: string): Observable<FriendSearchResult> {
    return this.http.get<FriendSearchResult>(`${API_BASE_URL}/friends/search`, {
      headers: this.authHeaders(),
      params: new HttpParams().set('email', email),
    });
  }

  sendFriendRequest(email: string, name?: string | null): Observable<FriendRequestResult> {
    return this.http.post<FriendRequestResult>(
      `${API_BASE_URL}/friends/requests`,
      { email, name: name || null },
      { headers: this.authHeaders() },
    );
  }

  listFriendRequests(): Observable<FriendRequestsResponse> {
    return this.http.get<FriendRequestsResponse>(`${API_BASE_URL}/friends/requests`, {
      headers: this.authHeaders(),
    });
  }

  acceptFriendRequest(id: string): Observable<FriendRequestResult> {
    return this.http.post<FriendRequestResult>(
      `${API_BASE_URL}/friends/requests/${id}/accept`,
      {},
      { headers: this.authHeaders() },
    );
  }

  declineFriendRequest(id: string): Observable<FriendRequestPublic> {
    return this.http.post<FriendRequestPublic>(
      `${API_BASE_URL}/friends/requests/${id}/decline`,
      {},
      { headers: this.authHeaders() },
    );
  }

  cancelFriendRequest(id: string): Observable<void> {
    return this.http.delete<void>(`${API_BASE_URL}/friends/requests/${id}`, { headers: this.authHeaders() });
  }

  learnMerchant(payload: {
    merchant: string;
    category_id?: string | null;
    account_id?: string | null;
  }): Observable<MerchantMemoryPublic> {
    return this.http.post<MerchantMemoryPublic>(`${API_BASE_URL}/ai/learn`, payload, {
      headers: this.authHeaders(),
    });
  }

  listMerchantMemory(): Observable<MerchantMemoryPublic[]> {
    return this.http.get<MerchantMemoryPublic[]>(`${API_BASE_URL}/ai/memory`, {
      headers: this.authHeaders(),
    });
  }

  deleteMerchantMemory(id: string): Observable<void> {
    return this.http.delete<void>(`${API_BASE_URL}/ai/memory/${id}`, { headers: this.authHeaders() });
  }

  /** Reads a statement without saving anything. Emits upload progress, then the result. */
  readStatement(
    file: File,
    accountId: string,
    options: { password?: string; columns?: Partial<Record<string, number>>; day_first?: boolean } = {},
  ): Observable<HttpEvent<StatementPreview>> {
    const form = new FormData();
    form.append('file', file, file.name);
    form.append('account_id', accountId);
    if (options.password) form.append('password', options.password);
    if (options.columns) form.append('columns', JSON.stringify(options.columns));
    if (options.day_first !== undefined) form.append('day_first', String(options.day_first));
    return this.http.post<StatementPreview>(`${API_BASE_URL}/imports/read`, form, {
      headers: this.authHeaders(),
      reportProgress: true,
      observe: 'events',
    });
  }

  saveStatement(body: StatementImportBody): Observable<StatementImportPublic> {
    return this.http.post<StatementImportPublic>(`${API_BASE_URL}/imports`, body, { headers: this.authHeaders() });
  }

  listImports(): Observable<StatementImportPublic[]> {
    return this.http.get<StatementImportPublic[]>(`${API_BASE_URL}/imports`, { headers: this.authHeaders() });
  }

  undoImport(id: string): Observable<{ removed: number; kept: number }> {
    return this.http.delete<{ removed: number; kept: number }>(`${API_BASE_URL}/imports/${id}`, {
      headers: this.authHeaders(),
    });
  }

  getPlan(): Observable<PlanStatus> {
    return this.http.get<PlanStatus>(`${API_BASE_URL}/plan`, { headers: this.authHeaders() });
  }

  getAiQuota(): Observable<AiQuota> {
    return this.http.get<AiQuota>(`${API_BASE_URL}/ai/quota`, { headers: this.authHeaders() });
  }

  getAiSamples(): Observable<SampleQuery[]> {
    return this.http.get<SampleQuery[]>(`${API_BASE_URL}/ai/samples`, { headers: this.authHeaders() });
  }

  /** One text, one model call, one JSON plan. Uses one of the user's AI queries. */
  planText(text: string): Observable<PlanResponse> {
    return this.http.post<PlanResponse>(`${API_BASE_URL}/ai/plan`, { text }, { headers: this.authHeaders() });
  }

  /** Re-check an edited plan. Free: no model call. */
  previewPlan(actions: PlanAction[]): Observable<PlanResponse> {
    return this.http.post<PlanResponse>(`${API_BASE_URL}/ai/plan/preview`, { actions }, { headers: this.authHeaders() });
  }

  applyPlan(actions: PlanAction[]): Observable<PlanApplyResponse> {
    return this.http.post<PlanApplyResponse>(`${API_BASE_URL}/ai/plan/apply`, { actions }, { headers: this.authHeaders() });
  }

  askLedger(question: string): Observable<AskResponse> {
    return this.http.post<AskResponse>(
      `${API_BASE_URL}/ai/ask`,
      { question },
      { headers: this.authHeaders() },
    );
  }

  getAiNudges(): Observable<NudgePublic[]> {
    return this.http.get<NudgePublic[]>(`${API_BASE_URL}/ai/nudges`, { headers: this.authHeaders() });
  }

  getOnboardingStatus(): Observable<OnboardingStatus> {
    return this.http.get<OnboardingStatus>(`${API_BASE_URL}/onboarding/status`, {
      headers: this.authHeaders(),
    });
  }

  completeTutorial(): Observable<OnboardingStatus> {
    return this.http.post<OnboardingStatus>(
      `${API_BASE_URL}/onboarding/tutorial/complete`,
      {},
      { headers: this.authHeaders() },
    );
  }

  /** Loads the sample pack for the profile's own country unless one is named (and it must match). */
  populateSampleData(countryCode?: string): Observable<OnboardingStatus> {
    return this.http.post<OnboardingStatus>(
      `${API_BASE_URL}/onboarding/sample-data/populate`,
      { country_code: countryCode },
      { headers: this.authHeaders() },
    );
  }

  clearSampleData(): Observable<OnboardingStatus> {
    return this.http.post<OnboardingStatus>(
      `${API_BASE_URL}/onboarding/sample-data/clear`,
      {},
      { headers: this.authHeaders() },
    ).pipe(
      tap((status) => {
        // Home's saved copy still holds the sample figures.
        sessionStorage.removeItem(`${HOME_CACHE_PREFIX}${this.auth.getUserId()}`);
        this.sampleCleared.next(status);
      }),
    );
  }

  updateAccount(id: string, changes: Record<string, unknown>): Observable<AccountPublic> {
    return this.http.patch<AccountPublic>(`${API_BASE_URL}/accounts/${id}`, changes, { headers: this.authHeaders() });
  }

  deleteAccount(id: string): Observable<void> {
    return this.http.delete<void>(`${API_BASE_URL}/accounts/${id}`, { headers: this.authHeaders() });
  }

  updateCategory(id: string, changes: Record<string, unknown>): Observable<CategoryPublic> {
    return this.http.patch<CategoryPublic>(`${API_BASE_URL}/categories/${id}`, changes, { headers: this.authHeaders() });
  }

  deleteCategory(id: string): Observable<void> {
    return this.http.delete<void>(`${API_BASE_URL}/categories/${id}`, { headers: this.authHeaders() });
  }

  updateBudget(id: string, changes: Record<string, unknown>): Observable<BudgetPublic> {
    return this.http.patch<BudgetPublic>(`${API_BASE_URL}/budgets/${id}`, changes, { headers: this.authHeaders() });
  }

  deleteBudget(id: string): Observable<void> {
    return this.http.delete<void>(`${API_BASE_URL}/budgets/${id}`, { headers: this.authHeaders() });
  }

  addGroupMembers(id: string, person_ids: string[]): Observable<GroupDetailPublic> {
    return this.http.post<GroupDetailPublic>(
      `${API_BASE_URL}/groups/${id}/members`,
      { person_ids },
      { headers: this.authHeaders() },
    );
  }

  updateGroup(id: string, changes: Record<string, unknown>): Observable<GroupDetailPublic> {
    return this.http.patch<GroupDetailPublic>(`${API_BASE_URL}/groups/${id}`, changes, { headers: this.authHeaders() });
  }

  deleteGroup(id: string): Observable<void> {
    return this.http.delete<void>(`${API_BASE_URL}/groups/${id}`, { headers: this.authHeaders() });
  }

  updatePerson(id: string, changes: Record<string, unknown>): Observable<PersonPublic> {
    return this.http.patch<PersonPublic>(`${API_BASE_URL}/people/${id}`, changes, { headers: this.authHeaders() });
  }

  deletePerson(id: string): Observable<void> {
    return this.http.delete<void>(`${API_BASE_URL}/people/${id}`, { headers: this.authHeaders() });
  }

  updateIou(id: string, changes: Record<string, unknown>): Observable<IouPublic> {
    return this.http.patch<IouPublic>(`${API_BASE_URL}/ious/${id}`, changes, { headers: this.authHeaders() });
  }

  deleteIou(id: string): Observable<void> {
    return this.http.delete<void>(`${API_BASE_URL}/ious/${id}`, { headers: this.authHeaders() });
  }

  exportAllData(): Observable<Blob> {
    return this.http.get(`${API_BASE_URL}/me/export`, { headers: this.authHeaders(), responseType: 'blob' });
  }

  clearAllData(proof: IdentityProof): Observable<void> {
    return this.http.post<void>(`${API_BASE_URL}/me/clear-data`, proof, { headers: this.authHeaders() });
  }

  deleteMyAccount(proof: IdentityProof): Observable<void> {
    return this.http.post<void>(`${API_BASE_URL}/me/delete`, proof, { headers: this.authHeaders() });
  }

  resetFirstLogin(): Observable<OnboardingStatus> {
    return this.http.post<OnboardingStatus>(
      `${API_BASE_URL}/onboarding/reset-first-login`,
      {},
      { headers: this.authHeaders() },
    );
  }
}
