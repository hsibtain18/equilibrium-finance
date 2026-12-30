import { Component, inject, input, output, signal } from '@angular/core';
import { takeUntilDestroyed, toObservable } from '@angular/core/rxjs-interop';
import { catchError, debounceTime, distinctUntilChanged, of, switchMap } from 'rxjs';

import { CategoryMatch } from '../../core/api/ledger.models';
import { LedgerService } from '../../core/api/ledger.service';
import { FromServerPipe, TPipe } from '../../core/i18n/t.pipe';

/**
 * Suggests a category for the merchant being typed. The match is applied straight
 * away when no category is chosen (or `autoApply` says the current one is only a
 * default); otherwise it is offered as a button.
 */
@Component({
  selector: 'app-smart-match',
  standalone: true,
  imports: [TPipe, FromServerPipe],
  templateUrl: './smart-match.component.html',
  styleUrl: './smart-match.component.scss',
  host: { '[hidden]': '!match()' },
})
export class SmartMatchComponent {
  private readonly ledger = inject(LedgerService);

  readonly merchant = input('');
  readonly categoryId = input('');
  readonly autoApply = input(false);
  readonly apply = output<string>();

  readonly match = signal<CategoryMatch | null>(null);

  constructor() {
    toObservable(this.merchant)
      .pipe(
        debounceTime(350),
        distinctUntilChanged(),
        switchMap((m) => {
          const text = m.trim();
          if (text.length < 2) return of(null);
          return this.ledger.matchCategory(text).pipe(catchError(() => of(null)));
        }),
        takeUntilDestroyed(),
      )
      .subscribe((match) => {
        const usable = match?.category_id ? match : null;
        this.match.set(usable);
        if (usable && (this.autoApply() || !this.categoryId())) this.apply.emit(usable.category_id!);
      });
  }

  use(): void {
    const id = this.match()?.category_id;
    if (id) this.apply.emit(id);
  }
}
