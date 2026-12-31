import { describeDraft } from './waiting-entry';
import { LocalOfflineDraft } from './offline-db';

function saved(payload: unknown, extra: Partial<LocalOfflineDraft> = {}): LocalOfflineDraft {
  return {
    id: 'd1',
    user_id: 'u1',
    payload_json: JSON.stringify(payload),
    created_at: '2026-12-30T08:00:00Z',
    status: 'queued',
    ...extra,
  };
}

describe('describeDraft', () => {
  it('reads a quick-add expense', () => {
    const row = describeDraft(saved({ kind: 'expense', amount: 350, merchant: 'Chai', occurred_on: '2026-12-31' }));
    expect(row).toEqual(jasmine.objectContaining({ label: 'Chai', amount: 350, type: 'expense', date: '2026-12-31' }));
    expect(row.failed).toBeNull();
  });

  it('tells income and transfers apart, and counts who it is split with', () => {
    expect(describeDraft(saved({ kind: 'transaction', payload: { txn_type: 'income', amount: 10 } })).type).toBe('income');
    expect(describeDraft(saved({ kind: 'transfer', payload: { amount: 10 } })).type).toBe('transfer');
    expect(describeDraft(saved({ kind: 'rich_expense', payload: { amount: 9, splits: [{}, {}, {}] } })).people).toBe(2);
  });

  it('keeps the reason the server refused it', () => {
    const row = describeDraft(saved({ kind: 'expense', amount: 1 }, { status: 'failed', last_error: 'Account not found' }));
    expect(row.failed).toBe('Account not found');
  });
});
