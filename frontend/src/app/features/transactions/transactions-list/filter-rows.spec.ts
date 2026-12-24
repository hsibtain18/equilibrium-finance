import { TransactionPublic } from '../../../core/api/ledger.models';
import { RowFilters, filterRows } from './filter-rows';

describe('filterRows', () => {
  const rows = [
    { id: '1', txn_type: 'expense', merchant: 'Careem', amount: '450.00', occurred_on: '2026-12-02', tags: 'work,ride' },
    { id: '2', txn_type: 'income', note: 'Salary', amount: '90000', occurred_on: '2026-12-20', tags: null },
  ] as unknown as TransactionPublic[];
  const none: RowFilters = {
    q: '', txn_type: '', account_id: '', category_id: '', tag: '', date_from: '', date_to: '',
    min_amount: null, max_amount: null,
  };
  const ids = (f: Partial<RowFilters>) => filterRows(rows, { ...none, ...f }).map((r) => r.id);

  it('filters the saved log the way the list does', () => {
    expect(ids({})).toEqual(['1', '2']);
    expect(ids({ q: 'care' })).toEqual(['1']);
    expect(ids({ txn_type: 'income' })).toEqual(['2']);
    expect(ids({ tag: '#ride' })).toEqual(['1']);
    expect(ids({ date_from: '2026-12-10' })).toEqual(['2']);
    expect(ids({ max_amount: 1000 })).toEqual(['1']);
  });
});
