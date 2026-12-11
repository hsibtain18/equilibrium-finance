import { ComponentFixture, TestBed, fakeAsync, tick } from '@angular/core/testing';
import { of } from 'rxjs';

import { MerchantSuggestion } from '../../core/api/ledger.models';
import { LedgerService } from '../../core/api/ledger.service';
import { MerchantSuggestionsComponent } from './merchant-suggestions.component';

describe('MerchantSuggestionsComponent', () => {
  let fixture: ComponentFixture<MerchantSuggestionsComponent>;
  let ledger: jasmine.SpyObj<LedgerService>;

  const careem: MerchantSuggestion = {
    name: 'Careem',
    verified: true,
    source: 'directory',
    category_hint: 'Transport',
    use_count: 0,
  };
  const corner: MerchantSuggestion = {
    name: 'Corner Cafe',
    verified: false,
    source: 'history',
    category_hint: null,
    use_count: 3,
  };

  beforeEach(() => {
    ledger = jasmine.createSpyObj('LedgerService', ['searchMerchants']);
    ledger.searchMerchants.and.returnValue(of([careem, corner]));
    TestBed.configureTestingModule({
      imports: [MerchantSuggestionsComponent],
      providers: [{ provide: LedgerService, useValue: ledger }],
    });
    fixture = TestBed.createComponent(MerchantSuggestionsComponent);
    fixture.componentRef.setInput('active', true);
  });

  it('searches after typing and marks verified merchants', fakeAsync(() => {
    fixture.componentRef.setInput('query', 'ca');
    fixture.detectChanges();
    tick(200);
    fixture.detectChanges();

    expect(ledger.searchMerchants).toHaveBeenCalledWith('ca');
    const el: HTMLElement = fixture.nativeElement;
    const rows = el.querySelectorAll('li');
    expect(rows.length).toBe(2);
    expect(rows[0].querySelector('.verified')).not.toBeNull();
    expect(rows[1].querySelector('.verified')).toBeNull();
    expect(rows[1].textContent).toContain('Used 3×');
  }));

  it('emits the pick and hides the list', fakeAsync(() => {
    const picked = jasmine.createSpy('picked');
    fixture.componentInstance.picked.subscribe(picked);
    fixture.componentRef.setInput('query', 'ca');
    fixture.detectChanges();
    tick(200);
    fixture.detectChanges();

    (fixture.nativeElement as HTMLElement).querySelector('button')!.click();
    fixture.detectChanges();

    expect(picked).toHaveBeenCalledWith(careem);
    expect((fixture.nativeElement as HTMLElement).querySelector('ul')).toBeNull();
  }));
});
