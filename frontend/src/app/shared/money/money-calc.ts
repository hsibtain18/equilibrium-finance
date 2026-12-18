/**
 * Tiny calculator engine behind the amount pad. The expression is a plain string such as
 * "1200+350*2" (ASCII operators). Nothing here uses eval.
 */

export type CalcKey = '0' | '1' | '2' | '3' | '4' | '5' | '6' | '7' | '8' | '9' | '.' | '+' | '-' | '*' | '/' | 'back' | 'clear';

const OPERATORS = '+-*/';
const MAX_INT_DIGITS = 9;
const MAX_DECIMALS = 2;

function isOperator(ch: string | undefined): boolean {
  return !!ch && OPERATORS.includes(ch);
}

/** The number being typed right now (everything after the last operator). */
function lastOperand(expr: string): string {
  let i = expr.length;
  while (i > 0 && !isOperator(expr[i - 1])) i--;
  return expr.slice(i);
}

/** True when the expression has more than a single number in it. */
export function hasOperator(expr: string): boolean {
  return [...expr].some((ch) => isOperator(ch));
}

/** Applies one key press and returns the new expression. Invalid presses change nothing. */
export function pressKey(expr: string, key: CalcKey): string {
  if (key === 'clear') return '';
  if (key === 'back') return expr.slice(0, -1);

  const operand = lastOperand(expr);

  if (isOperator(key)) {
    if (expr === '') return expr; // an amount never starts with an operator
    const last = expr[expr.length - 1];
    if (isOperator(last)) return expr.slice(0, -1) + key; // swap the operator
    if (last === '.') return expr.slice(0, -1) + key; // "12." + → "12+"
    return expr + key;
  }

  if (key === '.') {
    if (operand.includes('.')) return expr;
    return operand === '' ? `${expr}0.` : `${expr}.`;
  }

  // digit
  const [whole, frac] = operand.split('.');
  if (operand.includes('.')) {
    if ((frac ?? '').length >= MAX_DECIMALS) return expr;
    return expr + key;
  }
  if (whole === '0') return expr.slice(0, -1) + key; // no leading zeros
  if (whole.length >= MAX_INT_DIGITS) return expr;
  return expr + key;
}

/** Splits "12+3.5*2" into numbers and operators. Returns null when the text is malformed. */
function tokenize(expr: string): (number | string)[] | null {
  const tokens: (number | string)[] = [];
  let num = '';
  for (const ch of expr) {
    if (isOperator(ch)) {
      if (num === '' || num === '.') return null;
      tokens.push(Number(num), ch);
      num = '';
    } else if (/[\d.]/.test(ch)) {
      num += ch;
    } else {
      return null;
    }
  }
  if (num !== '' && num !== '.') tokens.push(Number(num));
  return tokens;
}

/**
 * Value of the expression with × ÷ before + −, rounded to two decimals.
 * A dangling operator ("12+") is ignored. Returns null when empty, malformed or dividing by zero.
 */
export function evaluateExpression(expr: string): number | null {
  let text = expr;
  while (text && (isOperator(text[text.length - 1]) || text.endsWith('.'))) {
    text = text.slice(0, -1);
  }
  if (!text) return null;
  const tokens = tokenize(text);
  if (!tokens || tokens.length === 0) return null;

  // First pass: × and ÷.
  const terms: (number | string)[] = [tokens[0]];
  for (let i = 1; i < tokens.length; i += 2) {
    const op = tokens[i] as string;
    const right = tokens[i + 1] as number;
    if (right === undefined) return null;
    if (op === '*' || op === '/') {
      const left = terms.pop() as number;
      if (op === '/' && right === 0) return null;
      terms.push(op === '*' ? left * right : left / right);
    } else {
      terms.push(op, right);
    }
  }

  // Second pass: + and −.
  let total = terms[0] as number;
  for (let i = 1; i < terms.length; i += 2) {
    const right = terms[i + 1] as number;
    total = terms[i] === '+' ? total + right : total - right;
  }
  if (!Number.isFinite(total)) return null;
  return Math.round(total * 100) / 100;
}

/** "1200+350*2" → "1,200 + 350 × 2" for display. A trailing point is kept while typing. */
export function formatExpression(expr: string): string {
  let out = '';
  let num = '';
  const flush = () => {
    if (num === '') return;
    const [whole, frac] = num.split('.');
    const grouped = Number(whole || '0').toLocaleString('en-US');
    out += num.includes('.') ? `${grouped}.${frac ?? ''}` : grouped;
    num = '';
  };
  for (const ch of expr) {
    if (isOperator(ch)) {
      flush();
      out += ` ${ch === '*' ? '×' : ch === '/' ? '÷' : ch === '-' ? '−' : '+'} `;
    } else {
      num += ch;
    }
  }
  flush();
  return out;
}

/** Number → editable expression text ("1200.5"), used when the pad opens on an existing amount. */
export function expressionFromValue(value: number | null | undefined): string {
  if (value === null || value === undefined || !Number.isFinite(value) || value <= 0) return '';
  return String(Math.round(value * 100) / 100);
}
