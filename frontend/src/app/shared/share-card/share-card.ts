import { saveBinaryFile } from '../files/save-file';

/**
 * A bill or a statement drawn as a picture, to send in a chat. It shows inline in WhatsApp (a PDF
 * has to be opened) and holds the whole list without the app's buttons around it (a screenshot does
 * not). Always light, so it reads the same whatever theme either phone uses.
 */
export interface ShareCard {
  title: string;
  subtitle?: string;
  amountLabel: string;
  amount: string;
  rows: { label: string; sub?: string; value: string }[];
  footer?: string;
  /** Said instead of the rows that did not fit, given how many there are. */
  more?: (count: number) => string;
  rtl?: boolean;
}

/** Longer lists become an unreadable strip once the chat shrinks them. */
export const MAX_ROWS = 20;

const WIDTH = 540;
const SCALE = 2;
const PAD = 28;
const HEADER = 92;
const TOTAL = 96;
const ROW = 54;
const LINE = 20;
const FONT = 'system-ui, -apple-system, "Segoe UI", Roboto, sans-serif';

export async function drawShareCard(card: ShareCard): Promise<Blob> {
  await document.fonts?.ready;
  const canvas = document.createElement('canvas');
  const ctx = canvas.getContext('2d')!;
  const rows = card.rows.slice(0, MAX_ROWS);
  const hidden = card.rows.length - rows.length;
  ctx.font = `14px ${FONT}`;
  const footer = card.footer ? wrap(ctx, card.footer, WIDTH - PAD * 2) : [];
  const height =
    HEADER + TOTAL + rows.length * ROW + (hidden > 0 ? LINE + 14 : 0) + footer.length * LINE + (footer.length ? 24 : 0) + 44;

  canvas.width = WIDTH * SCALE;
  canvas.height = height * SCALE;
  // Setting the size resets the context.
  ctx.scale(SCALE, SCALE);
  ctx.direction = card.rtl ? 'rtl' : 'ltr';
  const start = card.rtl ? WIDTH - PAD : PAD;
  const end = card.rtl ? PAD : WIDTH - PAD;

  const write = (text: string, x: number, y: number, size: number, color: string, weight = 400, align: CanvasTextAlign = 'start', max = WIDTH - PAD * 2) => {
    ctx.font = `${weight} ${size}px ${FONT}`;
    ctx.fillStyle = color;
    ctx.textAlign = align;
    ctx.fillText(fit(ctx, text, max), x, y);
  };

  ctx.fillStyle = '#ffffff';
  ctx.fillRect(0, 0, WIDTH, height);
  ctx.fillStyle = '#175244';
  ctx.fillRect(0, 0, WIDTH, HEADER);
  write(card.title, start, 44, 22, '#ffffff', 700);
  if (card.subtitle) write(card.subtitle, start, 70, 14, '#cfe3dc');

  let y = HEADER;
  ctx.fillStyle = '#f2f6f4';
  ctx.fillRect(0, y, WIDTH, TOTAL);
  write(card.amountLabel, start, y + 34, 14, '#5c6560', 600);
  // Amounts keep their own left-to-right order inside a right-to-left line.
  write(`\u2066${card.amount}\u2069`, start, y + 74, 34, '#175244', 700);
  y += TOTAL;

  for (const row of rows) {
    ctx.font = `600 15px ${FONT}`;
    const value = `\u2066${row.value}\u2069`;
    const room = WIDTH - PAD * 2 - ctx.measureText(value).width - 16;
    write(row.label, start, y + (row.sub ? 24 : 33), 15, '#1c1b19', 600, 'start', room);
    if (row.sub) write(row.sub, start, y + 42, 12, '#6b736f', 400, 'start', room);
    write(value, end, y + 33, 15, '#1c1b19', 600, 'end');
    ctx.fillStyle = '#e7e5de';
    ctx.fillRect(PAD, y + ROW - 1, WIDTH - PAD * 2, 1);
    y += ROW;
  }

  if (hidden > 0) {
    write(card.more?.(hidden) ?? `+${hidden}`, start, y + 22, 13, '#6b736f');
    y += LINE + 14;
  }
  if (footer.length) {
    y += 24;
    for (const line of footer) {
      write(line, start, y + 12, 14, '#1c1b19');
      y += LINE;
    }
  }
  write('USplit', end, height - 18, 13, '#1f6f5c', 700, 'end');

  return new Promise((resolve, reject) => canvas.toBlob((b) => (b ? resolve(b) : reject(new Error('no image'))), 'image/png'));
}

/** Draws the card and hands it to the share sheet (the browser downloads it). */
export async function shareCard(card: ShareCard, filename: string): Promise<void> {
  await saveBinaryFile(await drawShareCard(card), filename);
}

/** Cuts to the width with an ellipsis. */
function fit(ctx: CanvasRenderingContext2D, text: string, max: number): string {
  if (ctx.measureText(text).width <= max) return text;
  let cut = text;
  while (cut && ctx.measureText(`${cut}…`).width > max) cut = cut.slice(0, -1);
  return `${cut.trimEnd()}…`;
}

function wrap(ctx: CanvasRenderingContext2D, text: string, max: number): string[] {
  const lines: string[] = [];
  let line = '';
  for (const word of text.split(/\s+/)) {
    const next = line ? `${line} ${word}` : word;
    if (line && ctx.measureText(next).width > max) {
      lines.push(line);
      line = word;
    } else line = next;
  }
  return line ? [...lines, line] : lines;
}
