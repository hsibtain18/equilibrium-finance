import { TestBed } from '@angular/core/testing';

import { AvatarComponent } from './avatar.component';

describe('AvatarComponent', () => {
  function make(name: string, url: string | null) {
    const fixture = TestBed.createComponent(AvatarComponent);
    fixture.componentRef.setInput('name', name);
    fixture.componentRef.setInput('url', url);
    fixture.detectChanges();
    return { fixture, el: fixture.nativeElement as HTMLElement };
  }

  it('shows initials when there is no photo', () => {
    expect(make('Sara Khan', null).el.textContent?.trim()).toBe('SK');
    expect(make('', null).el.textContent?.trim()).toBe('?');
  });

  it('shows the photo and falls back to initials when it cannot load', () => {
    const { fixture, el } = make('Sara Khan', 'data:image/gif;base64,R0lGODlhAQABAAAAACw=');
    expect(el.querySelector('img')).not.toBeNull();
    el.querySelector('img')!.dispatchEvent(new Event('error'));
    fixture.detectChanges();
    expect(el.querySelector('img')).toBeNull();
    expect(el.textContent?.trim()).toBe('SK');
  });
});
