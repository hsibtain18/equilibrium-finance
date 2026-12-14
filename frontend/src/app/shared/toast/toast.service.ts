import { Injectable, signal } from '@angular/core';

export interface ToastAction {
  label: string;
  /** In-app route to open, e.g. a link to the thing that was just saved. */
  link?: string | unknown[];
  /** Or a callback, e.g. "Undo". */
  run?: () => void;
}

export interface Toast {
  id: number;
  text: string;
  kind: 'success' | 'error' | 'info';
  action?: ToastAction;
}

/** One small message at the bottom of the screen: "Saved", "Deleted · Undo", "Could not save". */
@Injectable({ providedIn: 'root' })
export class ToastService {
  readonly current = signal<Toast | null>(null);
  private seq = 0;
  private timer?: ReturnType<typeof setTimeout>;

  show(text: string, opts: { kind?: Toast['kind']; action?: ToastAction; durationMs?: number } = {}): void {
    const toast: Toast = { id: ++this.seq, text, kind: opts.kind ?? 'success', action: opts.action };
    this.current.set(toast);
    clearTimeout(this.timer);
    this.timer = setTimeout(() => this.dismiss(toast.id), opts.durationMs ?? (opts.action ? 6000 : 3500));
  }

  error(text: string): void {
    this.show(text, { kind: 'error', durationMs: 5000 });
  }

  dismiss(id?: number): void {
    const cur = this.current();
    if (cur && (id === undefined || cur.id === id)) this.current.set(null);
  }

  runAction(): void {
    const action = this.current()?.action;
    this.dismiss();
    action?.run?.();
  }
}
