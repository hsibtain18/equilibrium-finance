import { ComponentFixture, TestBed } from '@angular/core/testing';
import { provideRouter } from '@angular/router';
import { Subject, of, throwError } from 'rxjs';

import { OnboardingStatus, TransactionPublic } from '../../core/api/ledger.models';
import { LedgerService } from '../../core/api/ledger.service';
import { LocalOfflineDraft } from '../../core/offline/offline-db';
import { OfflineSyncService } from '../../core/offline/offline-sync.service';
import { QuickAddComponent } from './quick-add.component';
import { SampleLockService } from '../../core/onboarding/sample-lock.service';

describe('QuickAddComponent', () => {
  let fixture: ComponentFixture<QuickAddComponent>;
  let ledger: jasmine.SpyObj<LedgerService> & { changed: Subject<void> };

  let offline: jasmine.SpyObj<OfflineSyncService>;

  function setup(sampleActive = false): void {
    ledger = Object.assign(
      jasmine.createSpyObj('LedgerService', [
        'getOnboardingStatus',
        'listAccounts',
        'listCategories',
        'getQuickDefaults',
        'createExpense',
        'searchMerchants',
        'matchCategory',
      ]),
      { changed: new Subject<void>() },
    );
    ledger.getOnboardingStatus.and.returnValue(of({ sample_data_active: sampleActive } as OnboardingStatus));
    ledger.listAccounts.and.returnValue(
      of([
        { id: 'a1', name: 'Cash', account_type: 'cash', currency_code: 'PKR', balance: 0, created_at: '' },
        { id: 'a2', name: 'HBL', account_type: 'bank', currency_code: 'PKR', balance: 0, created_at: '' },
      ]),
    );
    ledger.listCategories.and.returnValue(
      of([
        { id: 'c1', name: 'Bills', kind: 'expense', icon: null },
        { id: 'c2', name: 'Food', kind: 'expense', icon: null },
        { id: 'c3', name: 'Fuel', kind: 'expense', icon: null },
      ]),
    );
    ledger.getQuickDefaults.and.returnValue(
      of({ account_id: 'a2', category_id: 'c3', recent_category_ids: ['c3', 'c2'] }),
    );
    ledger.createExpense.and.returnValue(of({ id: 't1', amount: '450', merchant: null } as TransactionPublic));

    offline = jasmine.createSpyObj<OfflineSyncService>('OfflineSyncService', ['enqueueExpenseDraft']);
    offline.enqueueExpenseDraft.and.returnValue(of({} as LocalOfflineDraft));

    TestBed.configureTestingModule({
      imports: [QuickAddComponent],
      providers: [
        provideRouter([]),
        { provide: LedgerService, useValue: ledger },
        { provide: OfflineSyncService, useValue: offline },
      ],
    });
    fixture = TestBed.createComponent(QuickAddComponent);
    fixture.detectChanges();
  }

  it('puts recent categories first and preselects the last account and category', () => {
    setup();
    const c = fixture.componentInstance;
    expect(c.categories().map((x) => x.id)).toEqual(['c3', 'c2', 'c1']);
    expect(c.form.controls.account_id.value).toBe('a2');
    expect(c.form.controls.category_id.value).toBe('c3');
  });

  it('saves an expense for today and announces the change', () => {
    setup();
    const c = fixture.componentInstance;
    const saved = jasmine.createSpy('saved');
    const changed = jasmine.createSpy('changed');
    c.saved.subscribe(saved);
    ledger.changed.subscribe(changed);

    c.form.patchValue({ amount: 450, merchant: ' Careem ' });
    c.submit();

    expect(ledger.createExpense).toHaveBeenCalledWith(
      jasmine.objectContaining({ account_id: 'a2', category_id: 'c3', amount: 450, merchant: 'Careem' }),
    );
    expect(saved).toHaveBeenCalled();
    expect(changed).toHaveBeenCalled();
  });

  it('keeps the expense on the phone when the server cannot be reached', () => {
    setup();
    ledger.createExpense.and.returnValue(throwError(() => ({ status: 0 })));
    const c = fixture.componentInstance;
    const closed = jasmine.createSpy('closed');
    c.closed.subscribe(closed);

    c.form.patchValue({ amount: 450 });
    c.submit();

    expect(offline.enqueueExpenseDraft).toHaveBeenCalledWith(jasmine.objectContaining({ amount: 450 }));
    expect(closed).toHaveBeenCalled();
  });

  it('does not save while sample data is active, and says why', () => {
    setup(true);
    const explain = spyOn(TestBed.inject(SampleLockService), 'explain').and.resolveTo(false);
    const c = fixture.componentInstance;
    c.form.patchValue({ amount: 450 });
    c.submit();
    expect(ledger.createExpense).not.toHaveBeenCalled();
    expect(explain).toHaveBeenCalled();
  });
});
