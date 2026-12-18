import { formatAmount, formatForInput, formatMoney, formatTyping, parseMoney } from './money-format';

describe('money-format', () => {
  it('shows whole amounts without decimals and cents with exactly two', () => {
    expect(formatAmount(1200)).toBe('1,200');
    expect(formatAmount(12.5)).toBe('12.50');
    expect(formatAmount(1234567.891)).toBe('1,234,567.89');
    expect(formatAmount(0.004)).toBe('0');
  });

  it('puts the sign before the symbol', () => {
    expect(formatMoney(-50.25, 'Rs')).toBe('-Rs\u00a050.25');
    expect(formatMoney('1200', '$')).toBe('$1,200');
    expect(formatMoney(null, 'Rs')).toBe('Rs\u00a00');
  });

  it('cleans typing: commas, one point, two decimals', () => {
    expect(formatTyping('1234567.891')).toBe('1,234,567.89');
    expect(formatTyping('12.')).toBe('12.');
    expect(formatTyping('.5')).toBe('0.5');
    expect(formatTyping('1.2.3')).toBe('1.23');
    expect(formatTyping('abc')).toBe('');
    expect(formatTyping('-40', 2, true)).toBe('-40');
    expect(formatTyping('-40')).toBe('40');
    expect(formatTyping('12.7', 0)).toBe('12');
  });

  it('parses typed text back to a number', () => {
    expect(parseMoney('1,234.56')).toBe(1234.56);
    expect(parseMoney('')).toBeNull();
    expect(parseMoney('-')).toBeNull();
  });

  it('writes model values into the box', () => {
    expect(formatForInput(null)).toBe('');
    expect(formatForInput(1500)).toBe('1,500');
    expect(formatForInput(12.5)).toBe('12.50');
    expect(formatForInput(-300)).toBe('-300');
  });
});
