import { Pipe, PipeTransform } from '@angular/core';

import { t } from './t';

/** `{{ 'Pay {0}' | t: name }}`. Pure: changing the language restarts the app. */
@Pipe({ name: 't', standalone: true })
export class TPipe implements PipeTransform {
  transform(text: string | null | undefined, ...args: unknown[]): string {
    return text ? t(text, ...args) : '';
  }
}
