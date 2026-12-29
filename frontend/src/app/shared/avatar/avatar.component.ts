import { Component, computed, input, linkedSignal } from '@angular/core';

/** A person's photo, or their initials when there is none. Fills the circle it is placed in. */
@Component({
  selector: 'app-avatar',
  standalone: true,
  template: `
    @if (photo(); as src) {
      <img [src]="src" alt="" referrerpolicy="no-referrer" loading="lazy" (error)="photo.set(null)" />
    } @else {
      {{ initials() }}
    }
  `,
  styles: `
    :host {
      display: contents;
      border-radius: inherit;
    }

    img {
      display: block;
      width: 100%;
      height: 100%;
      min-width: 0;
      min-height: 0;
      object-fit: cover;
      border-radius: inherit;
    }
  `,
})
export class AvatarComponent {
  readonly name = input<string | null | undefined>('');
  readonly url = input<string | null | undefined>(null);

  /** Cleared when the picture fails to load, set again when a new one arrives. */
  readonly photo = linkedSignal(() => this.url() || null);
  readonly initials = computed(
    () =>
      (this.name() ?? '')
        .trim()
        .split(/\s+/)
        .slice(0, 2)
        .map((part) => part[0]?.toUpperCase() ?? '')
        .join('') || '?',
  );
}
