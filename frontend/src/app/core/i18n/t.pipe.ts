import { Pipe, PipeTransform } from '@angular/core';

import { fromServer } from './server-text';
import { t } from './t';

/** `{{ 'Pay {0}' | t: name }}`. Pure: changing the language restarts the app. */
@Pipe({ name: 't', standalone: true })
export class TPipe implements PipeTransform {
  transform(text: string | null | undefined, ...args: unknown[]): string {
    return text ? t(text, ...args) : '';
  }
}

/** `{{ notification.title | fromServer }}` */
@Pipe({ name: 'fromServer', standalone: true })
export class FromServerPipe implements PipeTransform {
  transform(text: string | null | undefined, note = false): string {
    return fromServer(text, note);
  }
}
