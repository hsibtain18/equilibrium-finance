import { MAX_ROWS, ShareCard, drawShareCard } from './share-card';

const card = (rows: number): ShareCard => ({
  title: 'Open between Demo and Sara',
  amountLabel: 'Sara owes Demo',
  amount: 'Rs 1,200',
  rows: Array.from({ length: rows }, (_, i) => ({ label: `Dinner ${i}`, sub: '5 Dec', value: 'Rs 100' })),
  footer: 'Please settle when you can. Thanks, Demo.',
});

async function height(blob: Blob): Promise<number> {
  const image = await createImageBitmap(blob);
  return image.height;
}

describe('drawShareCard', () => {
  it('makes a PNG that grows with the list', async () => {
    const short = await drawShareCard(card(1));
    expect(short.type).toBe('image/png');
    expect(await height(await drawShareCard(card(5)))).toBeGreaterThan(await height(short));
  });

  it('stops listing rows before the picture becomes a strip', async () => {
    const full = await height(await drawShareCard(card(MAX_ROWS)));
    expect(await height(await drawShareCard(card(MAX_ROWS * 4)))).toBeLessThan(full + 100);
  });
});
