import { ComponentFixture, TestBed } from '@angular/core/testing';
import { ActivatedRoute } from '@angular/router';
import { of } from 'rxjs';

import { OnboardingStatus } from '../../../core/api/ledger.models';
import { LedgerService } from '../../../core/api/ledger.service';
import { AuthService } from '../../../core/auth/auth.service';
import { GroupDetailComponent } from './group-detail.component';

describe('GroupDetailComponent', () => {
  let fixture: ComponentFixture<GroupDetailComponent>;
  let ledger: jasmine.SpyObj<LedgerService>;

  beforeEach(async () => {
    ledger = jasmine.createSpyObj('LedgerService', ['getGroupDetail', 'settleGroup', 'getOnboardingStatus']);
    ledger.getOnboardingStatus.and.returnValue(of({ sample_data_active: false } as OnboardingStatus));
    ledger.getGroupDetail.and.returnValue(
      of({
        id: 'g1',
        name: 'Northern Trip',
        group_type: 'trip',
        status: 'open',
        members: [{ id: 'm1', role: 'owner', user_id: 'u1', person_id: null, display_name: 'You' }],
        expenses: [],
        balances: [{ person_id: 'p1', user_id: null, display_name: 'Mate', net_amount: '-500' }],
        pool: {
          total_spent: '1000',
          expense_count: 1,
          average_per_member: '500',
          your_share: '500',
          you_paid: '1000',
          members: [
            { person_id: null, user_id: 'u1', display_name: 'You', share: '500', paid: '1000' },
            { person_id: 'p1', user_id: null, display_name: 'Mate', share: '500', paid: '0' },
          ],
        },
        created_at: '2026-12-07T00:00:00Z',
      }),
    );

    await TestBed.configureTestingModule({
      imports: [GroupDetailComponent],
      providers: [
        { provide: LedgerService, useValue: ledger },
        { provide: AuthService, useValue: { getUserId: () => 'u1' } },
        { provide: ActivatedRoute, useValue: { snapshot: { paramMap: { get: () => 'g1' } } } },
      ],
    }).compileComponents();

    fixture = TestBed.createComponent(GroupDetailComponent);
    fixture.detectChanges();
  });

  it('shows balances and settle action', () => {
    expect(ledger.getGroupDetail).toHaveBeenCalledWith('g1');
    const el: HTMLElement = fixture.nativeElement;
    expect(el.textContent).toContain('Northern Trip');
    expect(el.textContent).toContain('Mate');
    expect(el.textContent).toContain('Settle trip');
  });

  it('shows the trip pool with your share and what you are owed', () => {
    const pool = (fixture.nativeElement as HTMLElement).querySelector('.pool')!;
    expect(pool).not.toBeNull();
    const text = pool.textContent!.replace(/\s+/g, ' ');
    expect(text).toContain('1,000');
    expect(text).toContain('Your share');
    expect(text).toContain('You are owed');
    expect(pool.querySelectorAll('.shares li').length).toBe(2);
  });
});
