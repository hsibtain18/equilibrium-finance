export interface AccountPublic {
  id: string;
  name: string;
  account_type: string;
  currency_code: string;
  balance: string | number;
  created_at: string;
}

export interface CategoryPublic {
  id: string;
  name: string;
  kind: string;
  icon: string | null;
}

export interface SplitPerson {
  name: string;
  avatar_url?: string | null;
}

export interface TransactionPublic {
  id: string;
  account_id: string;
  transfer_account_id?: string | null;
  category_id: string | null;
  group_id?: string | null;
  txn_type: string;
  amount: string | number;
  currency_code: string;
  occurred_on: string;
  note: string | null;
  merchant: string | null;
  tags?: string | null;
  receipt_url?: string | null;
  category_name: string | null;
  account_name: string | null;
  created_at: string;
  split_people?: SplitPerson[];
  /** False when a friend added it: it opens, but only they can change it. */
  can_edit?: boolean;
  added_by?: string | null;
}

export interface HomeSummary {
  spendable_today: string | number;
  currency_code: string;
  accounts: AccountPublic[];
  recent_transactions: TransactionPublic[];
}

export interface PersonPublic {
  id: string;
  display_name: string;
  email: string | null;
  phone: string | null;
  status: string;
  linked_user_id: string | null;
  created_at: string;
  avatar_url?: string | null;
}

export interface IouPublic {
  id: string;
  person_id: string;
  person_name: string | null;
  direction: string;
  amount: string | number;
  remaining_amount: string | number;
  currency_code: string;
  note: string | null;
  status: string;
  transaction_id?: string | null;
  created_at: string;
  avatar_url?: string | null;
}

export interface HistoryEvent {
  kind: 'split' | 'iou' | 'settlement' | 'shared_by_them' | string;
  at: string;
  title: string;
  detail: string | null;
  amount: string | number;
  direction: 'they_owe' | 'i_owe' | string | null;
  transaction_id: string | null;
  iou_id: string | null;
  remaining: string | number | null;
  status: string | null;
}

/** What a friend's own ledger says you owe them, beyond what you recorded yourself. */
export interface FriendRecordedDebt {
  person_id: string;
  person_name: string;
  amount: string | number;
  currency_code: string;
  avatar_url?: string | null;
}

export interface PersonHistory {
  person: PersonPublic;
  they_owe: string | number;
  i_owe: string | number;
  net: string | number;
  open_count: number;
  they_recorded: string | number;
  events: HistoryEvent[];
}

export interface ReminderPreview {
  count: number;
  total: string | number;
  currency_code: string;
  title: string;
  lines: string[];
  /** WhatsApp message with the grid inside a monospace block. */
  text: string;
}

export interface ReminderResult {
  sent: boolean;
  count: number;
  total: string | number;
  currency_code: string;
  title: string;
  lines: string[];
}

export interface SplitLine {
  person_id: string | null;
  name: string;
  is_you: boolean;
  amount: string | number;
  paid: string | number;
  owes: string | number;
  iou_status: 'open' | 'settled' | 'none' | string;
  iou_remaining: string | number;
  iou_direction: string | null;
  avatar_url?: string | null;
  /** The person who added the expense and paid the bill. */
  is_owner?: boolean;
  share_type?: string;
  shares?: number;
  is_payer?: boolean;
}

export interface GroupPublic {
  id: string;
  name: string;
  group_type: string;
  status: string;
  member_count: number;
  created_at: string;
}

export interface GroupMemberPublic {
  id: string;
  role: string;
  user_id: string | null;
  person_id: string | null;
  display_name: string | null;
  avatar_url?: string | null;
}

export interface GroupBalancePublic {
  person_id: string | null;
  user_id: string | null;
  display_name: string;
  net_amount: string | number;
  avatar_url?: string | null;
}

export interface GroupDetailPublic {
  id: string;
  name: string;
  group_type: string;
  status: string;
  members: GroupMemberPublic[];
  expenses: TransactionPublic[];
  balances: GroupBalancePublic[];
  pool: GroupPool | null;
  created_at: string;
}

export interface GroupPoolMember {
  person_id: string | null;
  user_id: string | null;
  display_name: string;
  share: string | number;
  paid: string | number;
  avatar_url?: string | null;
}

export interface GroupPool {
  total_spent: string | number;
  expense_count: number;
  average_per_member: string | number;
  your_share: string | number;
  you_paid: string | number;
  members: GroupPoolMember[];
}

export interface SettingsPublic {
  hide_balances: boolean;
  display_name: string | null;
  phone: string | null;
  city: string | null;
  email: string | null;
}

export interface OnboardingStatus {
  tutorial_completed: boolean;
  sample_data_active: boolean;
  sample_country_code: string | null;
  has_accounts: boolean;
  has_transactions: boolean;
  is_empty: boolean;
  show_sample_clear_prompt: boolean;
}

export interface InvitePublic {
  id: string;
  person_id: string;
  person_name: string | null;
  channel: string;
  target: string;
  status: string;
  token: string;
  created_at: string;
}

export interface CategorySpend {
  category_id: string | null;
  name: string;
  amount: number | string;
  previous_amount: number | string;
  share_pct: number;
}

export interface MonthlyReport {
  year: number;
  month: number;
  currency_code: string;
  spent: number | string;
  income: number | string;
  net: number | string;
  previous_spent: number | string;
  change_pct: number | null;
  categories: CategorySpend[];
}

export interface RangeReport {
  date_from: string;
  date_to: string;
  currency_code: string;
  spent: number | string;
  income: number | string;
  net: number | string;
  months: { month: string; spent: number | string; income: number | string }[];
  categories: { category_id: string | null; name: string; amount: number | string; share_pct: number }[];
}

export interface BudgetPublic {
  id: string;
  category_id: string;
  category_name: string | null;
  year: number;
  month: number;
  limit_amount: string | number;
  spent_amount: string | number;
  progress_pct: number;
  warning: boolean;
  currency_code: string;
}

export interface SavingsPublic {
  id: string;
  name: string;
  target_amount: string | number;
  current_amount: string | number;
  progress_pct: number;
  currency_code: string;
  created_at: string;
}

export interface RecurringPublic {
  id: string;
  account_id: string;
  account_name: string | null;
  category_id: string | null;
  category_name: string | null;
  txn_type: string;
  amount: string | number;
  currency_code: string;
  note: string | null;
  merchant: string | null;
  frequency: string;
  interval: number;
  start_on: string;
  end_on: string | null;
  next_run_on: string;
  is_active: boolean;
  created_at: string;
}

export interface RecurringRunResult {
  created: number;
  rules_processed: number;
}

export interface NotificationPublic {
  id: string;
  title: string;
  body: string;
  kind: string;
  is_read: boolean;
  created_at: string;
}

export interface OfflineDraftPublic {
  id: string;
  payload_json: string;
  status: string;
  created_at: string;
}

export interface TransactionEditPublic {
  id: string;
  change_summary: string;
  edited_by: string;
  created_at: string;
}

export type AiDraftKind = 'expense' | 'income' | 'transfer' | 'iou';

export interface PersonRef {
  person_id: string | null;
  name: string;
}

export interface AiDraft {
  kind: AiDraftKind;
  amount: string | number | null;
  occurred_on: string;
  merchant: string | null;
  note: string | null;
  account_id: string | null;
  account_hint: string | null;
  to_account_id: string | null;
  to_account_hint: string | null;
  category_id: string | null;
  category_hint: string | null;
  split_with: PersonRef[];
  split_mode: 'equal' | null;
  person: PersonRef | null;
  iou_direction: 'they_owe' | 'i_owe' | null;
  memory_applied: boolean;
  confidence: number;
  warnings: string[];
  source_text: string | null;
}

export interface ParseExpenseResponse {
  drafts: AiDraft[];
  source: 'llm' | 'heuristic' | string;
  raw_text: string;
  model: string | null;
}

export interface AiStatus {
  enabled: boolean;
  llm_reachable: boolean;
  model: string;
  base_url: string;
  fallback_heuristic: boolean;
}

export type FriendRelationship =
  | 'none'
  | 'self'
  | 'friend'
  | 'request_sent'
  | 'request_received'
  | 'other_country';

export interface FriendSearchResult {
  email: string;
  found: boolean;
  name: string | null;
  relationship: FriendRelationship;
  request_id: string | null;
}

export interface FriendRequestPublic {
  id: string;
  direction: 'incoming' | 'outgoing';
  status: 'pending' | 'accepted' | 'declined' | 'cancelled';
  other_name: string;
  other_email: string;
  other_on_app: boolean;
  email_status: 'sent' | 'failed' | 'not_configured' | null;
  created_at: string;
  other_avatar_url?: string | null;
}

export interface FriendRequestResult {
  request: FriendRequestPublic;
  outcome: 'request_sent' | 'invite_sent' | 'accepted';
  message: string;
  invite_link: string | null;
  person_id?: string | null;
}

export interface FriendRequestsResponse {
  incoming: FriendRequestPublic[];
  outgoing: FriendRequestPublic[];
}

export interface RecentExpense {
  merchant: string | null;
  amount: string | number;
  account_id: string;
  category_id: string | null;
}

export interface QuickDefaults {
  account_id: string | null;
  category_id: string | null;
  recent_category_ids: string[];
  recent_expenses?: RecentExpense[];
}

export interface CategoryMatch {
  category_id: string | null;
  category_name: string | null;
  reason: 'memory' | 'history' | 'directory' | null;
  confidence: 'high' | 'medium' | null;
  detail: string | null;
}

export interface MerchantSuggestion {
  name: string;
  verified: boolean;
  source: 'history' | 'directory' | 'popular';
  category_hint: string | null;
  use_count: number;
}

export interface MerchantMemoryPublic {
  id: string;
  merchant_display: string;
  category_id: string | null;
  category_name: string | null;
  account_id: string | null;
  account_name: string | null;
  use_count: number;
  updated_at: string;
}

export interface AskRow {
  label: string;
  amount: string | number;
  detail: string | null;
}

export interface AskResponse {
  intent: string;
  answer: string;
  period_label: string | null;
  date_from: string | null;
  date_to: string | null;
  total: string | number | null;
  rows: AskRow[];
  source: 'rules' | 'llm' | string;
}

export interface NudgePublic {
  id: string;
  kind: 'budget' | 'recurring' | 'iou' | 'pace' | 'quiet' | string;
  severity: 'info' | 'warn' | 'critical';
  title: string;
  body: string;
  action_url: string | null;
}

// --- AI plan: one text becomes one JSON plan of ordered actions ---

export interface AiQuota {
  enforced: boolean;
  limit: number;
  used: number;
  remaining: number;
  window_hours: number;
  next_available_at: string | null;
  slot_free_at: string[];
}

export interface PlanSplitLine {
  name: string;
  amount: string | number;
  is_you: boolean;
  is_new_friend: boolean;
}

export interface PlanStep {
  index: number;
  type: string;
  summary: string;
  status: 'preview' | 'done' | 'failed' | 'skipped';
  warnings: string[];
  issues: string[];
  split: PlanSplitLine[];
  id: string | null;
  result: { total: string; count: number; rows: { date: string; label: string; amount: string }[] } | null;
}

export type PlanAction = Record<string, unknown> & { type: string };

export interface PlanResponse {
  kind: 'write' | 'query' | 'empty';
  steps: PlanStep[];
  actions: PlanAction[];
  deferred: string[];
  warnings: string[];
  can_apply: boolean;
  quota: AiQuota;
  model: string | null;
  prompt_tokens: number;
  completion_tokens: number;
}

export interface PlanApplyResponse {
  steps: PlanStep[];
  applied: number;
  failed: boolean;
}

export interface SampleQuery {
  id: string;
  level: 'simple' | 'nested' | 'question';
  title: string;
  text: string;
  steps: string[];
  note: string | null;
  example_json: Record<string, unknown>;
}

export type PlanKind = 'trips' | 'recurring' | 'budgets' | 'goals' | 'reminders';

/** A null count means no limit. */
export type PlanCounts = Record<PlanKind | 'report_months', number | null>;

export interface PlanStatus {
  /** Whether the free plan limits are switched on at all. */
  enabled: boolean;
  plan: 'free' | 'plus';
  limits: PlanCounts;
  free: PlanCounts;
  used: Record<PlanKind, number>;
  ai_free: number;
  ai_plus: number;
}

export interface StatementRow {
  occurred_on: string;
  description: string;
  merchant: string | null;
  amount: string | number;
  /** in = credit, out = debit */
  direction: 'in' | 'out';
  is_transfer: boolean;
  other_account_id: string | null;
  category_id: string | null;
  /** Suggested, but the person has no such category yet. */
  new_category: string | null;
  duplicate: boolean;
  unsure: boolean;
}

export interface StatementPreview {
  rows: StatementRow[];
  date_from: string | null;
  date_to: string | null;
  closing_balance: string | number | null;
  balance_checked: boolean;
  balance_errors: number;
  /** Opening balance plus the rows gives the closing balance. Null when the file doesn't print both. */
  totals_match?: boolean | null;
  day_first: boolean;
  dates_unclear: boolean;
  /** Filled when the person has to say which column is which. */
  columns: { index: number; title: string; samples: string[] }[];
}

export interface StatementImportBody {
  client_key: string;
  account_id: string;
  file_name: string;
  balance: 'statement' | 'add' | 'keep';
  closing_balance: string | number | null;
  rows: Omit<StatementRow, 'duplicate' | 'unsure'>[];
}

export interface StatementImportPublic {
  id: string;
  account_id: string;
  file_name: string;
  date_from: string;
  date_to: string;
  saved: number;
  money_in: string | number;
  money_out: string | number;
  created_at: string;
}
