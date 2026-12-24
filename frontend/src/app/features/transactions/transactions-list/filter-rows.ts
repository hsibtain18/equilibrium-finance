import { TransactionPublic } from '../../../core/api/ledger.models';

export interface RowFilters {
  q: string;
  txn_type: string;
  account_id: string;
  category_id: string;
  tag: string;
  date_from: string;
  date_to: string;
  min_amount: number | null;
  max_amount: number | null;
}

/** The list's filters, applied on the phone to the saved month log. */
export function filterRows(rows: TransactionPublic[], f: RowFilters): TransactionPublic[] {
  const q = f.q.trim().toLowerCase();
  const tag = f.tag.trim().toLowerCase().replace(/^#/, '');
  return rows.filter((r) => {
    const amount = Number(r.amount) || 0;
    const tags = (r.tags ?? '').toLowerCase().split(',').map((t) => t.trim());
    return (
      (!q || [r.merchant, r.note, r.category_name, r.tags].some((v) => v?.toLowerCase().includes(q))) &&
      (!f.txn_type || r.txn_type === f.txn_type) &&
      (!f.account_id || r.account_id === f.account_id) &&
      (!f.category_id || r.category_id === f.category_id) &&
      (!tag || tags.includes(tag)) &&
      (!f.date_from || r.occurred_on >= f.date_from) &&
      (!f.date_to || r.occurred_on <= f.date_to) &&
      (!f.min_amount || amount >= f.min_amount) &&
      (!f.max_amount || amount <= f.max_amount)
    );
  });
}
