import { Component } from '@angular/core';

import { LANGUAGES, Language, chooseLanguage, language } from '../../core/i18n/t';
import { TPipe } from '../../core/i18n/t.pipe';

/** Each language is listed in its own script, so it can be found from any other. */
@Component({
  selector: 'app-language-picker',
  standalone: true,
  imports: [TPipe],
  template: `
    <select [attr.aria-label]="'Language' | t" (change)="pick($any($event.target).value)">
      @for (l of languages; track l.code) {
        <option [value]="l.code" [selected]="l.code === current" [attr.lang]="l.code">{{ l.name }}</option>
      }
    </select>
  `,
  styles: `
    :host {
      justify-self: end;
    }
    select {
      min-height: 40px;
      padding: 0 0.75rem;
      border: 0;
      border-radius: 999px;
      background: var(--eq-surface-container-high);
      color: var(--eq-on-surface);
      font: inherit;
      font-size: 13px;
      font-weight: 600;
    }
  `,
})
export class LanguagePickerComponent {
  readonly languages = LANGUAGES;
  readonly current = language();

  pick(code: Language): void {
    if (code !== this.current) chooseLanguage(code);
  }
}
