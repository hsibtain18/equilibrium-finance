import { ComponentFixture, TestBed } from '@angular/core/testing';
import { of } from 'rxjs';

import { AuthService } from '../../../core/auth/auth.service';
import { SocialButtonsComponent } from './social-buttons.component';

describe('SocialButtonsComponent', () => {
  let fixture: ComponentFixture<SocialButtonsComponent>;
  let auth: jasmine.SpyObj<AuthService>;

  beforeEach(async () => {
    auth = jasmine.createSpyObj('AuthService', ['listSocialProviders', 'socialLogin']);
    auth.listSocialProviders.and.returnValue(
      of([
        {
          provider_key: 'google',
          display_name: 'Google',
          client_id: 'client-123',
          icon: 'google',
          sort_order: 1,
        },
      ]),
    );

    await TestBed.configureTestingModule({
      imports: [SocialButtonsComponent],
      providers: [{ provide: AuthService, useValue: auth }],
    }).compileComponents();

    fixture = TestBed.createComponent(SocialButtonsComponent);
    fixture.detectChanges();
  });

  it('renders enabled providers from the API', () => {
    const text = (fixture.nativeElement as HTMLElement).textContent || '';
    expect(text).toContain('Google');
    expect(text).toContain('or continue with');
  });
});
