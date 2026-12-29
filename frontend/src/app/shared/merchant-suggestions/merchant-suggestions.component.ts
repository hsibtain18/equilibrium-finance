import { Component, inject, input, output, signal } from '@angular/core';
import { takeUntilDestroyed, toObservable } from '@angular/core/rxjs-interop';
import { catchError, debounceTime, distinctUntilChanged, of, switchMap } from 'rxjs';

import { MerchantSuggestion } from '../../core/api/ledger.models';
import { LedgerService } from '../../core/api/ledger.service';
import { t } from '../../core/i18n/t';
import { TPipe } from '../../core/i18n/t.pipe';

/**
 * Dropdown of merchant matches for a text field. The parent owns the input and
 * passes its text in `query`; `active` should follow the field's focus.
 */
@Component({
  selector: 'app-merchant-suggestions',
  standalone: true,
  imports: [TPipe],
  templateUrl: './merchant-suggestions.component.html',
  styleUrl: './merchant-suggestions.component.scss',
})
export class MerchantSuggestionsComponent {
  private readonly ledger = inject(LedgerService);

  readonly query = input('');
  readonly active = input(false);
  readonly picked = output<MerchantSuggestion>();

  readonly results = signal<MerchantSuggestion[]>([]);
  private lastPicked = '';

  constructor() {
    toObservable(this.query)
      .pipe(
        debounceTime(180),
        distinctUntilChanged(),
        switchMap((q) => {
          const text = q.trim();
          if (!text || text === this.lastPicked) return of([]);
          return this.ledger.searchMerchants(text).pipe(catchError(() => of([])));
        }),
        takeUntilDestroyed(),
      )
      .subscribe((list) => this.results.set(list));
  }

  pick(item: MerchantSuggestion): void {
    this.lastPicked = item.name;
    this.results.set([]);
    this.picked.emit(item);
  }

  meta(item: MerchantSuggestion): string {
    const parts: string[] = [];
    if (item.category_hint) parts.push(item.category_hint);
    if (item.source === 'history') parts.push(item.use_count > 1 ? t('Used {0}×', item.use_count) : t('Used before'));
    if (item.source === 'popular') parts.push(t('Popular'));
    return parts.join(' · ');
  }
}
