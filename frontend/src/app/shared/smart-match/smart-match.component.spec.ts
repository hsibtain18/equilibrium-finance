import { ComponentFixture, TestBed, fakeAsync, tick } from '@angular/core/testing';
import { of } from 'rxjs';

import { CategoryMatch } from '../../core/api/ledger.models';
import { LedgerService } from '../../core/api/ledger.service';
import { SmartMatchComponent } from './smart-match.component';

describe('SmartMatchComponent', () => {
  let fixture: ComponentFixture<SmartMatchComponent>;
  let applied: jasmine.Spy;

  const transport: CategoryMatch = {
    category_id: 'c-transport',
    category_name: 'Transport',
    reason: 'directory',
    confidence: 'medium',
    detail: 'Careem is a verified transport merchant',
  };

  function setup(categoryId: string, autoApply = false): void {
    const ledger = jasmine.createSpyObj('LedgerService', ['matchCategory']);
    ledger.matchCategory.and.returnValue(of(transport));
    TestBed.configureTestingModule({
      imports: [SmartMatchComponent],
      providers: [{ provide: LedgerService, useValue: ledger }],
    });
    fixture = TestBed.createComponent(SmartMatchComponent);
    applied = jasmine.createSpy('apply');
    fixture.componentInstance.apply.subscribe(applied);
    fixture.componentRef.setInput('categoryId', categoryId);
    fixture.componentRef.setInput('autoApply', autoApply);
    fixture.componentRef.setInput('merchant', 'Careem');
    fixture.detectChanges();
    tick(400);
    fixture.detectChanges();
  }

  it('applies the match when no category is chosen', fakeAsync(() => {
    setup('');
    expect(applied).toHaveBeenCalledWith('c-transport');
  }));

  it('offers the match as a button when another category is chosen', fakeAsync(() => {
    setup('c-food');
    expect(applied).not.toHaveBeenCalled();
    const button = (fixture.nativeElement as HTMLElement).querySelector('button')!;
    expect(fixture.nativeElement.textContent).toContain('Smart match · Transport');
    button.click();
    expect(applied).toHaveBeenCalledWith('c-transport');
  }));

  it('overrides a default category when autoApply is on', fakeAsync(() => {
    setup('c-food', true);
    expect(applied).toHaveBeenCalledWith('c-transport');
  }));
});
