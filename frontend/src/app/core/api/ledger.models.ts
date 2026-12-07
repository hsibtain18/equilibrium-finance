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

export interface TransactionPublic {
  id: string;
  account_id: string;
  category_id: string | null;
  txn_type: string;
  amount: string | number;
  currency_code: string;
  occurred_on: string;
  note: string | null;
  merchant: string | null;
  category_name: string | null;
  account_name: string | null;
  created_at: string;
}

export interface HomeSummary {
  spendable_today: string | number;
  currency_code: string;
  accounts: AccountPublic[];
  recent_transactions: TransactionPublic[];
}
