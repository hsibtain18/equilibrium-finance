import { Injectable, inject } from '@angular/core';
import { ActionSheetController } from '@ionic/angular/standalone';
import { Observable, firstValueFrom } from 'rxjs';

import { apiErrorMessage } from '../../core/api/api-status.service';
import { LedgerService } from '../../core/api/ledger.service';
import { ConfirmService } from '../confirm/confirm.service';
import { ToastService } from '../toast/toast.service';

export interface RowAction {
  id: string;
  text: string;
  destructive?: boolean;
}

/** The "⋮" menu on a row, and what happens after an edit or delete. */
@Injectable({ providedIn: 'root' })
export class ItemActionsService {
  private readonly sheets = inject(ActionSheetController);
  private readonly confirm = inject(ConfirmService);
  private readonly toast = inject(ToastService);
  private readonly ledger = inject(LedgerService);

  async menu(header: string, actions: RowAction[]): Promise<string | null> {
    const sheet = await this.sheets.create({
      header,
      cssClass: 'eq-sheet',
      buttons: [
        ...actions.map((a) => ({ text: a.text, data: a.id, role: a.destructive ? 'destructive' : undefined })),
        { text: 'Cancel', role: 'cancel' },
      ],
    });
    await sheet.present();
    const { data } = await sheet.onDidDismiss<string>();
    return data ?? null;
  }

  confirmDelete(header: string, message: string, confirmText = 'Delete'): Promise<boolean> {
    return this.confirm.ask({ header, message, confirmText, destructive: true });
  }

  /** Runs a change and says how it went. True when it worked. */
  async run(change: Observable<unknown>, done: string): Promise<boolean> {
    try {
      await firstValueFrom(change, { defaultValue: undefined });
    } catch (err) {
      const status = (err as { status?: number })?.status;
      this.toast.error(
        status === 0 ? 'This needs an internet connection.' : apiErrorMessage(err, 'That did not work.'),
      );
      return false;
    }
    this.ledger.changed.next();
    this.toast.show(done);
    return true;
  }
}
