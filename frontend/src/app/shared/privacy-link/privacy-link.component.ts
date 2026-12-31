import { Component } from '@angular/core';

import { PRIVACY_URL } from '../../core/api/api-config';
import { TPipe } from '../../core/i18n/t.pipe';

/** Opens the privacy policy in the browser. */
@Component({
  selector: 'app-privacy-link',
  standalone: true,
  imports: [TPipe],
  template: `<a [href]="url" target="_blank" rel="noopener">{{ 'Privacy policy' | t }}</a>`,
  styles: [
    `
      :host {
        display: block;
        margin-top: 0.75rem;
        text-align: center;
        font-size: 0.85rem;
      }
    `,
  ],
})
export class PrivacyLinkComponent {
  protected readonly url = PRIVACY_URL;
}
