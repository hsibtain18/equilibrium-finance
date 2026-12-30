import { provideHttpClient } from '@angular/common/http';
import { provideHttpClientTesting } from '@angular/common/http/testing';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { ActivatedRoute, provideRouter } from '@angular/router';
import { of, throwError } from 'rxjs';

import { OnboardingStatus, PersonHistory, ReminderPreview, ReminderResult } from '../../../core/api/ledger.models';
import { LedgerService } from '../../../core/api/ledger.service';
import { ConfirmService } from '../../../shared/confirm/confirm.service';
import { FriendDetailComponent } from './friend-detail.component';

function history(overrides: Partial<PersonHistory> = {}): PersonHistory {
  return {
    person: {
      id: 'p1',
      display_name: 'Sara Khan',
      email: 'sara@example.com',
      phone: null,
      status: 'on_app',
      linked_user_id: 'u2',
      created_at: '2026-12-01T00:00:00Z',
    },
    they_owe: '2000',
    i_owe: '0',
    net: '2000',
    open_count: 2,
    they_recorded: '0',
    events: [
      {
        kind: 'split',
        at: '2026-12-10T10:00:00Z',
        title: 'Dinner',
        detail: 'Shared expense',
        amount: '1500',
        direction: 'they_owe',
        transaction_id: 't1',
        iou_id: 'i1',
        remaining: '1000',
        status: 'open',
      },
      {
        kind: 'settlement',
        at: '2026-12-11T10:00:00Z',
        title: 'Payment received',
        detail: 'JazzCash',
        amount: '500',
        direction: 'they_owe',
        transaction_id: 't1',
        iou_id: 'i1',
        remaining: null,
        status: null,
      },
    ],
    ...overrides,
  };
}

describe('FriendDetailComponent', () => {
  let fixture: ComponentFixture<FriendDetailComponent>;
  let component: FriendDetailComponent;
  let ledger: jasmine.SpyObj<LedgerService>;
  let confirm: jasmine.SpyObj<ConfirmService>;

  beforeEach(async () => {
    ledger = jasmine.createSpyObj<LedgerService>('LedgerService', [
      'getPersonHistory',
      'settleWithPerson',
      'getOnboardingStatus',
      'getReminder',
      'remindPerson',
    ]);
    confirm = jasmine.createSpyObj<ConfirmService>('ConfirmService', ['askText', 'ask']);
    ledger.getOnboardingStatus.and.returnValue(of({ sample_data_active: false } as OnboardingStatus));
    ledger.getPersonHistory.and.returnValue(of(history()));

    await TestBed.configureTestingModule({
      imports: [FriendDetailComponent],
      providers: [
        provideHttpClient(),
        provideHttpClientTesting(),
        provideRouter([]),
        { provide: LedgerService, useValue: ledger },
        { provide: ConfirmService, useValue: confirm },
        { provide: ActivatedRoute, useValue: { snapshot: { paramMap: { get: () => 'p1' } } } },
      ],
    }).compileComponents();
    fixture = TestBed.createComponent(FriendDetailComponent);
    component = fixture.componentInstance;
    fixture.detectChanges();
  });

  it('shows what they owe, the open count and the bills and payments', () => {
    const text = (fixture.nativeElement as HTMLElement).textContent ?? '';
    expect(ledger.getPersonHistory).toHaveBeenCalledWith('p1');
    expect(text).toContain('Sara Khan');
    expect(text).toContain('Owes you overall');
    expect(text).toContain('2 open bills');
    expect(text).toContain('Dinner');
    expect(text).toContain('Payment received');
    expect(text).toMatch(/Rs\s*1,000\s*still open/);
  });

  it('filters the timeline to payments only', () => {
    component.filter.set('payments');
    fixture.detectChanges();
    const text = (fixture.nativeElement as HTMLElement).textContent ?? '';
    expect(text).toContain('Payment received');
    expect(text).not.toContain('Dinner');
  });

  it('records one payment across their open bills and refreshes the totals', async () => {
    confirm.askText.and.resolveTo('1200');
    ledger.settleWithPerson.and.returnValue(of(history({ they_owe: '800', net: '800', open_count: 1 })));
    await component.settle('they_owe');
    fixture.detectChanges();
    expect(ledger.settleWithPerson).toHaveBeenCalledWith('p1', 1200, 'they_owe');
    expect(component.theyOwe()).toBe(800);
    expect((fixture.nativeElement as HTMLElement).textContent).toContain('1 open bill');
  });

  it('does nothing when the amount prompt is cancelled', async () => {
    confirm.askText.and.resolveTo(null);
    await component.settle('they_owe');
    expect(ledger.settleWithPerson).not.toHaveBeenCalled();
  });

  describe('reminders', () => {
    const preview: ReminderPreview = {
      count: 1,
      total: '1000',
      currency_code: 'PKR',
      title: 'Hassan reminds you: PKR 1,000 open',
      lines: ['1. 10 Dec · Dinner · PKR 1,000'],
      text: 'Hi Sara, here is what is open.',
    };

    it('shows the reminder card when they owe you', () => {
      const text = (fixture.nativeElement as HTMLElement).textContent ?? '';
      expect(text).toContain('Remind Sara Khan');
      expect(text).toContain('Send in app');
    });

    it('opens WhatsApp to their number with the message filled in', async () => {
      ledger.getReminder.and.returnValue(of(preview));
      const open = spyOn(window, 'open');
      component.history.set(history({ person: { ...history().person, phone: '+92 300 123-4567' } }));
      await component.openWhatsApp();
      expect(open).toHaveBeenCalledWith(
        `https://wa.me/923001234567?text=${encodeURIComponent(preview.text)}`,
        '_blank',
        'noopener',
      );
    });

    it('uses the share screen when no phone is saved', async () => {
      ledger.getReminder.and.returnValue(of(preview));
      const open = spyOn(window, 'open');
      await component.openWhatsApp();
      expect(String(open.calls.mostRecent().args[0])).toContain('https://wa.me/?text=');
    });

    it('puts only the bills they still owe on the picture, with what is left of each', () => {
      const card = component.pictureCard();
      expect(card.rows.length).toBe(1);
      expect(card.rows[0].label).toBe('Dinner');
      expect(card.rows[0].value).toMatch(/1,000/);
      expect(card.amount).toMatch(/2,000/);
    });

    it('sends nothing when the confirmation is cancelled', async () => {
      confirm.ask.and.resolveTo(false);
      await component.remindInApp();
      expect(ledger.remindPerson).not.toHaveBeenCalled();
    });

    it('sends in the app after confirming and shows what was sent', async () => {
      confirm.ask.and.resolveTo(true);
      const sent: ReminderResult = { sent: true, count: 1, total: '1000', currency_code: 'PKR', title: preview.title, lines: preview.lines };
      ledger.remindPerson.and.returnValue(of(sent));
      await component.remindInApp();
      expect(ledger.remindPerson).toHaveBeenCalledWith('p1');
      expect(component.message()).toContain('Reminder sent to Sara Khan');
    });
  });

  it('shows an error with retry when the history cannot load', () => {
    ledger.getPersonHistory.and.returnValue(throwError(() => ({ status: 404, error: { detail: 'Person not found' } })));
    component.load();
    fixture.detectChanges();
    expect(component.state()).toBe('error');
    expect((fixture.nativeElement as HTMLElement).textContent).toContain('Person not found');
  });
});
