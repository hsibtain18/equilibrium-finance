import { NgTemplateOutlet } from '@angular/common';
import { Component, inject } from '@angular/core';
import { RouterLink } from '@angular/router';

import { AuthService } from '../../../../core/auth/auth.service';
import { CurrencyService } from '../../../../core/currency/currency.service';
import { AvatarComponent } from '../../../../shared/avatar/avatar.component';
import { MoneyInputDirective } from '../../../../shared/money/money-input.directive';
import { MoneyPipe } from '../../../../shared/money/money.pipe';
import { ExpenseSplit } from '../expense-split';
import { SplitItemsComponent } from '../split-items/split-items.component';
import { TPipe } from '../../../../core/i18n/t.pipe';

/** The "Split with friends" card: who is in, what each person owes, and who paid. */
@Component({
  selector: 'app-split-card',
  standalone: true,
  imports: [TPipe, AvatarComponent, MoneyInputDirective, MoneyPipe, NgTemplateOutlet, RouterLink, SplitItemsComponent],
  templateUrl: './split-card.component.html',
  styleUrl: './split-card.component.scss',
})
export class SplitCardComponent {
  protected readonly cur = inject(CurrencyService);
  protected readonly auth = inject(AuthService);
  protected readonly split = inject(ExpenseSplit);
}
