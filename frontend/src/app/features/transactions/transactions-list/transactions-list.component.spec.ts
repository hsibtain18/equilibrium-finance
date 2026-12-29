import { provideHttpClient } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { TestBed } from '@angular/core/testing';
import { provideRouter } from '@angular/router';

import { TransactionsListComponent } from './transactions-list.component';

const rows = (from: number, count: number) =>
  Array.from({ length: count }, (_, i) => ({
    id: `t${from + i}`, txn_type: 'expense', amount: '1', occurred_on: '2026-01-01', currency_code: 'PKR', tags: null,
  }));

describe('TransactionsListComponent paging', () => {
  let http: HttpTestingController;
  let page: TransactionsListComponent;

  beforeEach(() => {
    TestBed.configureTestingModule({
      imports: [TransactionsListComponent],
      providers: [provideHttpClient(), provideHttpClientTesting(), provideRouter([])],
    });
    http = TestBed.inject(HttpTestingController);
    page = TestBed.createComponent(TransactionsListComponent).componentInstance;
  });

  const list = () => http.expectOne((r) => r.url.endsWith('/transactions'));
  const totals = () => http.expectOne((r) => r.url.endsWith('/transactions/totals'));

  it('shows the full count and net flow, and loads the rest on request', () => {
    page.search();
    list().flush(rows(0, 100));
    totals().flush({ count: 130, net: '-130.00' });
    expect(page.count()).toBe(130);
    expect(page.netFlow()).toBe(-130);
    expect(page.hasMore()).toBeTrue();

    page.loadMore();
    const next = list();
    expect(next.request.params.get('offset')).toBe('100');
    next.flush(rows(99, 31)); // one row overlaps the first page
    expect(page.rows().length).toBe(130);
    expect(page.hasMore()).toBeFalse();
  });

  it('counts the loaded rows when the server has no totals', () => {
    page.search();
    list().flush(rows(0, 3));
    totals().flush('no', { status: 422, statusText: 'Unprocessable' });
    expect(page.count()).toBe(3);
    expect(page.netFlow()).toBe(-3);
  });

  it('loads older entries by itself when the end of the list is in view', async () => {
    const fixture = TestBed.createComponent(TransactionsListComponent);
    fixture.componentInstance.search();
    list().flush(rows(0, 100));
    totals().flush({ count: 101, net: '-101' });
    const more = spyOn(fixture.componentInstance, 'loadMore');
    document.body.append(fixture.nativeElement);
    (fixture.nativeElement as HTMLElement).style.cssText = 'position:fixed;bottom:0';
    TestBed.flushEffects();
    http.match(() => true);
    fixture.componentInstance.ngOnInit = () => undefined;
    fixture.detectChanges();
    await new Promise((r) => setTimeout(r, 200));
    expect(more).toHaveBeenCalled();
  });

  it('ignores a slow answer to an earlier search', () => {
    page.search();
    const old = list();
    page.search();
    expect(old.cancelled).toBeTrue();
  });
});
