import { HttpErrorResponse, HttpEventType, HttpResponse } from '@angular/common/http';
import { TestBed } from '@angular/core/testing';
import { provideRouter } from '@angular/router';
import { Subject, of, throwError } from 'rxjs';

import { StatementPreview, StatementRow } from '../../core/api/ledger.models';
import { LedgerService } from '../../core/api/ledger.service';
import { ConfirmService } from '../../shared/confirm/confirm.service';
import { StatementImportComponent } from './statement-import.component';

const row = (changes: Partial<StatementRow> = {}): StatementRow => ({
  occurred_on: '2026-11-03', description: 'POS KFC', merchant: 'KFC', amount: '1850.00', direction: 'out',
  is_transfer: false, other_account_id: null, category_id: null, new_category: 'Food', duplicate: false, unsure: false,
  ...changes,
});
const preview = (rows: StatementRow[], more: Partial<StatementPreview> = {}): StatementPreview => ({
  rows, date_from: '2026-11-03', date_to: '2026-11-03', closing_balance: null, balance_checked: false,
  balance_errors: 0, day_first: true, dates_unclear: false, columns: [], ...more,
});

describe('StatementImportComponent', () => {
  let ledger: jasmine.SpyObj<LedgerService>;
  let confirm: jasmine.SpyObj<ConfirmService>;

  function open() {
    ledger = jasmine.createSpyObj<LedgerService>(
      'LedgerService',
      ['listAccounts', 'listCategories', 'listImports', 'readStatement', 'saveStatement', 'undoImport'],
      { changed: new Subject<void>() },
    );
    confirm = jasmine.createSpyObj<ConfirmService>('ConfirmService', ['askText', 'ask']);
    ledger.listAccounts.and.returnValue(of([
      { id: 'b', name: 'HBL', account_type: 'bank', currency_code: 'PKR', balance: '10', created_at: '' },
      { id: 'c', name: 'Cash', account_type: 'cash', currency_code: 'PKR', balance: '10', created_at: '' },
    ]));
    ledger.listCategories.and.returnValue(of([]));
    ledger.listImports.and.returnValue(of([]));
    TestBed.configureTestingModule({
      imports: [StatementImportComponent],
      providers: [
        provideRouter([]),
        { provide: LedgerService, useValue: ledger },
        { provide: ConfirmService, useValue: confirm },
      ],
    });
    const fixture = TestBed.createComponent(StatementImportComponent);
    fixture.detectChanges();
    const choose = () =>
      fixture.componentInstance.pick({ files: [new File(['x'], 'nov.pdf')], value: 'x' } as unknown as HTMLInputElement);
    return { fixture, page: fixture.componentInstance, choose };
  }

  it('shows upload progress, then reading, then the list', () => {
    const { page, choose, fixture } = open();
    const events = new Subject<never>();
    ledger.readStatement.and.returnValue(events);
    choose();
    events.next({ type: HttpEventType.UploadProgress, loaded: 40, total: 100 } as never);
    expect([page.step(), page.percent()]).toEqual(['upload', 40]);
    events.next({ type: HttpEventType.UploadProgress, loaded: 100, total: 100 } as never);
    expect(page.step()).toBe('read');
    events.next(new HttpResponse({ body: preview([row()]) }) as never);
    fixture.detectChanges();
    expect(page.screen()).toBe('review');
    expect(fixture.nativeElement.textContent).toContain('KFC');
  });

  it('asks for the password of a locked file and tries again with it', async () => {
    const { page, choose } = open();
    ledger.readStatement.and.returnValues(
      throwError(() => new HttpErrorResponse({ status: 423, error: { detail: 'Locked' } })),
      of(new HttpResponse({ body: preview([row()]) })),
    );
    confirm.askText.and.resolveTo('s3cret');
    choose();
    await Promise.resolve();
    await Promise.resolve();
    expect(ledger.readStatement.calls.mostRecent().args[2]?.password).toBe('s3cret');
    expect(page.screen()).toBe('review');
  });

  it('leaves out duplicates and transfers with no account, and saves the rest', () => {
    const { page, choose, fixture } = open();
    ledger.readStatement.and.returnValue(of(new HttpResponse({
      body: preview([row(), row({ duplicate: true }), row({ is_transfer: true })]),
    })));
    ledger.saveStatement.and.returnValue(of({
      id: 'i', account_id: 'b', file_name: 'nov.pdf', date_from: '2026-11-03', date_to: '2026-11-03', saved: 1,
      money_in: 0, money_out: '1850', created_at: '',
    }));
    choose();
    expect(page.kept().length).toBe(1);
    page.save();
    fixture.detectChanges();
    const body = ledger.saveStatement.calls.mostRecent().args[0];
    expect(body.rows.length).toBe(1);
    expect(body.rows[0]).not.toEqual(jasmine.objectContaining({ keep: true }));
    expect(page.screen()).toBe('done');
    expect(page.skipped()).toBe(2);
    expect(fixture.nativeElement.textContent).toContain('1 transactions saved');
  });

  it('only offers an old closing balance, without choosing it', () => {
    const { page, choose } = open();
    ledger.readStatement.and.returnValue(
      of(new HttpResponse({ body: preview([row()], { closing_balance: '500', date_to: '2020-01-31' }) })),
    );
    choose();
    expect(page.balance()).toBe('keep');
  });

  it('asks which column is which when the layout is new', () => {
    const { page, choose } = open();
    ledger.readStatement.and.returnValue(of(new HttpResponse({
      body: preview([], { columns: [{ index: 0, title: 'Tareekh', samples: [] }, { index: 1, title: 'Raqam', samples: [] }] }),
    })));
    choose();
    expect(page.screen()).toBe('columns');
    page.choose('date', 0);
    expect(page.columnsReady()).toBeFalse();
    page.choose('amount', 1);
    expect(page.columnsReady()).toBeTrue();
    page.useColumns();
    expect(ledger.readStatement.calls.mostRecent().args[2]?.columns).toEqual({ date: 0, amount: 1 });
  });
});
