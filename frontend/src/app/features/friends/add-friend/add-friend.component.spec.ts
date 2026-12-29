import { AuthService } from '../../../core/auth/auth.service';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { provideRouter } from '@angular/router';
import { of, throwError } from 'rxjs';

import {
  FriendRequestPublic,
  FriendRequestResult,
  FriendSearchResult,
} from '../../../core/api/ledger.models';
import { LedgerService } from '../../../core/api/ledger.service';
import { AddFriendComponent } from './add-friend.component';

function req(overrides: Partial<FriendRequestPublic> = {}): FriendRequestPublic {
  return {
    id: 'r1',
    direction: 'incoming',
    status: 'pending',
    other_name: 'Sara Khan',
    other_email: 'sara@example.com',
    other_on_app: true,
    email_status: null,
    created_at: '2026-12-10T10:00:00Z',
    ...overrides,
  };
}

function search(overrides: Partial<FriendSearchResult> = {}): FriendSearchResult {
  return {
    email: 'sara@example.com',
    found: true,
    name: 'Sara Khan',
    relationship: 'none',
    request_id: null,
    ...overrides,
  };
}

describe('AddFriendComponent', () => {
  let fixture: ComponentFixture<AddFriendComponent>;
  let component: AddFriendComponent;
  let ledger: jasmine.SpyObj<LedgerService>;

  beforeEach(async () => {
    ledger = jasmine.createSpyObj<LedgerService>('LedgerService', [
      'searchFriendByEmail',
      'sendFriendRequest',
      'listFriendRequests',
      'acceptFriendRequest',
      'declineFriendRequest',
      'cancelFriendRequest',
    ]);
    ledger.listFriendRequests.and.returnValue(of({ incoming: [], outgoing: [] }));

    await TestBed.configureTestingModule({
      imports: [AddFriendComponent],
      providers: [
        { provide: AuthService, useValue: { currentUser: () => null } },provideRouter([]), { provide: LedgerService, useValue: ledger }],
    }).compileComponents();

    fixture = TestBed.createComponent(AddFriendComponent);
    component = fixture.componentInstance;
    fixture.detectChanges();
  });

  it('does not search for an invalid email', () => {
    component.setEmail('not-an-email');
    component.search();
    expect(ledger.searchFriendByEmail).not.toHaveBeenCalled();
    expect(component.emailValid()).toBeFalse();
  });

  it('searches by exact email and shows a registered user', () => {
    ledger.searchFriendByEmail.and.returnValue(of(search()));
    component.setEmail('  sara@example.com ');
    component.search();
    fixture.detectChanges();

    expect(ledger.searchFriendByEmail).toHaveBeenCalledWith('sara@example.com');
    const card = fixture.nativeElement.querySelector('[data-testid="search-result"]') as HTMLElement;
    expect(card.textContent).toContain('Sara Khan');
    expect(card.textContent).toContain('Send friend request');
  });

  it('does not offer a request to someone in another country', () => {
    ledger.searchFriendByEmail.and.returnValue(of(search({ relationship: 'other_country' })));
    component.setEmail('sara@example.com');
    component.search();
    fixture.detectChanges();

    const card = fixture.nativeElement.querySelector('[data-testid="search-result"]') as HTMLElement;
    expect(card.textContent).toContain('different country and currency');
    expect(card.textContent).not.toContain('Send friend request');
    expect(card.querySelector('button.eq-cta-primary')).toBeNull();
  });

  it('offers an email invite when the address is not registered', () => {
    ledger.searchFriendByEmail.and.returnValue(of(search({ found: false, name: null })));
    component.setEmail('new@example.com');
    component.search();
    fixture.detectChanges();

    const card = fixture.nativeElement.querySelector('[data-testid="search-result"]') as HTMLElement;
    expect(card.textContent).toContain('Not on USplit yet');
    expect(card.textContent).toContain('Send invite by email');
  });

  it('shows the invite link when email delivery is not configured', () => {
    ledger.searchFriendByEmail.and.returnValue(of(search({ email: 'new@example.com', found: false, name: null })));
    const result: FriendRequestResult = {
      request: req({ direction: 'outgoing', other_on_app: false, email_status: 'not_configured' }),
      outcome: 'invite_sent',
      message: 'Email is not set up, share this link yourself.',
      invite_link: 'http://localhost:4200/auth/register?email=new%40example.com',
    };
    ledger.sendFriendRequest.and.returnValue(of(result));
    component.setEmail('new@example.com');
    component.search();
    component.send();
    fixture.detectChanges();

    expect(ledger.sendFriendRequest).toHaveBeenCalledWith('new@example.com', null);
    const input = fixture.nativeElement.querySelector('input[aria-label="Invite link"]') as HTMLInputElement;
    expect(input.value).toContain('/auth/register?email=');
  });

  it('accepts an incoming request and reloads the list', () => {
    ledger.listFriendRequests.and.returnValues(
      of({ incoming: [req()], outgoing: [] }),
      of({ incoming: [], outgoing: [] }),
    );
    ledger.acceptFriendRequest.and.returnValue(
      of({ request: req({ status: 'accepted' }), outcome: 'accepted', message: 'You are now friends.', invite_link: null }),
    );
    component.loadRequests();
    expect(component.incoming().length).toBe(1);

    component.accept(component.incoming()[0]);
    expect(ledger.acceptFriendRequest).toHaveBeenCalledWith('r1');
    expect(component.incoming().length).toBe(0);
    expect(component.notice()?.message).toBe('You are now friends.');
  });

  it('surfaces server errors', () => {
    ledger.searchFriendByEmail.and.returnValue(throwError(() => ({ error: { detail: 'Too many searches' } })));
    component.setEmail('sara@example.com');
    component.search();
    expect(component.error()).toBe('Too many searches');
  });
});
