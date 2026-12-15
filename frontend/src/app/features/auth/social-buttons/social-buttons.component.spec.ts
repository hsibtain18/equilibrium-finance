import { ComponentFixture, TestBed } from '@angular/core/testing';
import { of } from 'rxjs';

import { AuthService } from '../../../core/auth/auth.service';
import { SocialButtonsComponent } from './social-buttons.component';

describe('SocialButtonsComponent', () => {
  let fixture: ComponentFixture<SocialButtonsComponent>;
  let auth: jasmine.SpyObj<AuthService>;

  beforeEach(async () => {
    auth = jasmine.createSpyObj('AuthService', ['listSocialProviders', 'socialStartUrl']);
    auth.socialStartUrl.and.returnValue('http://127.0.0.1:8000/api/v1/auth/social/google/start');
    auth.listSocialProviders.and.returnValue(
      of([
        {
          provider_key: 'google',
          display_name: 'Google',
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

  it('sends the browser to the API start URL', () => {
    const go = spyOn(
      fixture.componentInstance as unknown as { go: (url: string) => void },
      'go',
    );
    (fixture.nativeElement as HTMLElement).querySelector('button')?.click();
    expect(auth.socialStartUrl).toHaveBeenCalledWith('google', undefined);
    expect(go).toHaveBeenCalled();
  });
});
