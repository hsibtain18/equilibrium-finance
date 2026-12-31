import { localToday } from '../../shared/date/local-date';
import { t } from '../i18n/t';
import { LocalOfflineDraft } from './offline-db';

/** An entry saved on this phone that the server does not have yet, ready to show. */
export interface WaitingEntry {
  id: string;
  label: string;
  amount: number;
  type: 'expense' | 'income' | 'transfer';
  date: string;
  /** Others it is split with. */
  people: number;
  /** Why the server refused it, if it did. */
  failed: string | null;
}

export function describeDraft(d: LocalOfflineDraft): WaitingEntry {
  let body: Record<string, unknown> = {};
  let kind = '';
  try {
    const data = JSON.parse(d.payload_json) as Record<string, unknown>;
    kind = String(data['kind']);
    body = (data['payload'] ?? data) as Record<string, unknown>;
  } catch {
    // Unreadable: the row still shows as waiting, so it can be deleted.
  }
  const type = kind === 'transfer' ? 'transfer' : body['txn_type'] === 'income' ? 'income' : 'expense';
  const splits = (body['splits'] as unknown[] | undefined) ?? [];
  const fallback = type === 'transfer' ? t('Transfer') : type === 'income' ? t('Income') : t('Expense');
  return {
    id: d.id,
    label: String(body['merchant'] || body['note'] || fallback),
    amount: Number(body['amount'] ?? 0),
    type,
    date: String(body['occurred_on'] || localToday(new Date(d.created_at))),
    people: Math.max(splits.length - 1, 0),
    failed: d.status === 'failed' ? (d.last_error ?? t('Could not sync')) : null,
  };
}
