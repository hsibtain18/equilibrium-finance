import { Component, computed, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';

import { CurrencyService } from '../../../../core/currency/currency.service';
import { MoneyInputDirective } from '../../../../shared/money/money-input.directive';
import { ExpenseSplit, round2 } from '../expense-split';
import { TPipe } from '../../../../core/i18n/t.pipe';

/** Split a restaurant bill by items: who had what, with tax and tip shared in proportion. */
@Component({
  selector: 'app-split-items',
  standalone: true,
  imports: [TPipe, FormsModule, MoneyInputDirective],
  templateUrl: './split-items.component.html',
  styleUrl: './split-items.component.scss',
})
export class SplitItemsComponent {
  protected readonly cur = inject(CurrencyService);
  protected readonly split = inject(ExpenseSplit);

  readonly itemsOpen = signal(false);
  readonly items = signal<{ name: string; price: number | null; who: string[] }[]>([{ name: '', price: null, who: [] }]);
  readonly extra = signal<number | null>(null);
  readonly itemsTotal = computed(
    () => round2(this.items().reduce((s, i) => s + (i.price ?? 0), 0) + (this.extra() ?? 0)),
  );

  addItem(): void {
    this.items.update((l) => [...l, { name: '', price: null, who: [] }]);
  }

  removeItem(index: number): void {
    this.items.update((l) => (l.length > 1 ? l.filter((_, i) => i !== index) : l));
  }

  editItem(index: number, patch: Partial<{ name: string; price: number | null }>): void {
    this.items.update((l) => l.map((it, i) => (i === index ? { ...it, ...patch } : it)));
  }

  /** An item with nobody ticked is shared by everyone. */
  toggleItemPerson(index: number, key: string): void {
    this.items.update((l) =>
      l.map((it, i) =>
        i !== index ? it : { ...it, who: it.who.includes(key) ? it.who.filter((k) => k !== key) : [...it.who, key] },
      ),
    );
  }

  applyItems(): void {
    const keys = this.split.keys();
    if (!keys.length) return;
    const owed: Record<string, number> = Object.fromEntries(keys.map((k) => [k, 0]));
    for (const item of this.items()) {
      const price = item.price ?? 0;
      if (price <= 0) continue;
      const sharers = item.who.length ? item.who.filter((k) => keys.includes(k)) : keys;
      const each = price / (sharers.length || keys.length);
      for (const k of sharers.length ? sharers : keys) owed[k] += each;
    }
    const subtotal = keys.reduce((s, k) => s + owed[k], 0);
    const extra = this.extra() ?? 0;
    if (extra > 0) {
      for (const k of keys) owed[k] += subtotal > 0 ? (extra * owed[k]) / subtotal : extra / keys.length;
    }
    const total = round2(subtotal + extra);
    if (total <= 0) return;
    const amounts = Object.fromEntries(keys.map((k) => [k, round2(owed[k])])) as Record<string, number>;
    const drift = round2(total - Object.values(amounts).reduce((a, b) => a + b, 0));
    if (drift !== 0) {
      const biggest = keys.reduce((a, b) => (amounts[b] > amounts[a] ? b : a));
      amounts[biggest] = round2(amounts[biggest] + drift);
    }
    this.split.total.setValue(total);
    this.split.setExact(amounts);
    this.itemsOpen.set(false);
  }
}
