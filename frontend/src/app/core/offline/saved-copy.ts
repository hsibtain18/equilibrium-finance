/** The last copy of server data kept on this phone, so screens still work without a connection. */
const PREFIX = 'eq_saved:';

export function readSaved<T>(userId: string, key: string): T | undefined {
  try {
    const raw = localStorage.getItem(`${PREFIX}${userId}:${key}`);
    return raw === null ? undefined : (JSON.parse(raw) as T);
  } catch {
    return undefined;
  }
}

export function writeSaved(userId: string, key: string, value: unknown): void {
  try {
    localStorage.setItem(`${PREFIX}${userId}:${key}`, JSON.stringify(value));
  } catch {
    // Storage full or disabled: the app still works online.
  }
}

export function clearSaved(): void {
  Object.keys(localStorage)
    .filter((k) => k.startsWith(PREFIX))
    .forEach((k) => localStorage.removeItem(k));
}
