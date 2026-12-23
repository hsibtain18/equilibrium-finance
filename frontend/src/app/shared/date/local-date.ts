/**
 * Today as YYYY-MM-DD on the user's own calendar. `toISOString()` gives the UTC day, which in
 * Pakistan is still yesterday until 5 AM.
 */
export function localToday(now = new Date()): string {
  const pad = (n: number) => String(n).padStart(2, '0');
  return `${now.getFullYear()}-${pad(now.getMonth() + 1)}-${pad(now.getDate())}`;
}
