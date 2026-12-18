import { CalcKey, evaluateExpression, expressionFromValue, formatExpression, hasOperator, pressKey } from './money-calc';

function type(keys: CalcKey[], start = ''): string {
  return keys.reduce((expr, key) => pressKey(expr, key), start);
}

describe('money-calc', () => {
  describe('evaluateExpression', () => {
    it('adds several amounts', () => {
      expect(evaluateExpression('1200+350+75')).toBe(1625);
    });

    it('does × and ÷ before + and −', () => {
      expect(evaluateExpression('10+2*3')).toBe(16);
      expect(evaluateExpression('100-20/4')).toBe(95);
    });

    it('rounds to two decimals', () => {
      expect(evaluateExpression('10/3')).toBe(3.33);
      expect(evaluateExpression('0.1+0.2')).toBe(0.3);
    });

    it('ignores a dangling operator or point', () => {
      expect(evaluateExpression('50+')).toBe(50);
      expect(evaluateExpression('50.')).toBe(50);
    });

    it('returns null for empty input and division by zero', () => {
      expect(evaluateExpression('')).toBeNull();
      expect(evaluateExpression('5/0')).toBeNull();
    });
  });

  describe('pressKey', () => {
    it('builds a multi-amount sum', () => {
      expect(type(['1', '2', '0', '0', '+', '3', '5', '0', '+', '7', '5'])).toBe('1200+350+75');
    });

    it('does not start with an operator', () => {
      expect(type(['+', '5'])).toBe('5');
    });

    it('swaps a repeated operator', () => {
      expect(type(['5', '+', '-'])).toBe('5-');
    });

    it('allows one point per number and two decimals', () => {
      expect(type(['1', '.', '5', '.', '2', '5', '9'])).toBe('1.52');
      expect(type(['1', '+', '.', '5'])).toBe('1+0.5');
    });

    it('drops leading zeros', () => {
      expect(type(['0', '0', '7'])).toBe('7');
    });

    it('backspaces and clears', () => {
      expect(type(['1', '2', 'back'])).toBe('1');
      expect(type(['1', '+', '2', 'clear'])).toBe('');
    });

    it('caps a number at nine digits', () => {
      expect(type(['1', '1', '1', '1', '1', '1', '1', '1', '1', '1'])).toBe('111111111');
    });
  });

  describe('display helpers', () => {
    it('formats with commas and symbols', () => {
      expect(formatExpression('1200+350*2')).toBe('1,200 + 350 × 2');
      expect(formatExpression('12.')).toBe('12.');
      expect(formatExpression('9-4/2')).toBe('9 − 4 ÷ 2');
    });

    it('detects whether there is more than one number', () => {
      expect(hasOperator('12')).toBeFalse();
      expect(hasOperator('12+3')).toBeTrue();
    });

    it('starts from an existing amount', () => {
      expect(expressionFromValue(1200)).toBe('1200');
      expect(expressionFromValue(12.5)).toBe('12.5');
      expect(expressionFromValue(null)).toBe('');
    });
  });
});
