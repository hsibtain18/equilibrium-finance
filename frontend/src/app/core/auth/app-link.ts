/** The app's URL scheme. The Android intent-filter and APP_SCHEME in the API must match it. */
export const APP_SCHEME = 'com.equilibrium.finance';

const STARTED_KEY = 'eq_social_started';
/** As long as the API keeps a Google sign-in open. */
const WAIT_MS = 10 * 60_000;

export function markSocialStart(now = Date.now()): void {
  localStorage.setItem(STARTED_KEY, String(now));
}

/**
 * The in-app route for a link coming back from Google sign-in, or null. A link counts only once,
 * and only after a sign-in started on this phone, so a web page or another app cannot sign the
 * user in to someone else's account.
 */
export function socialReturnRoute(url: string, now = Date.now()): string | null {
  const prefix = `${APP_SCHEME}://`;
  const path = url.startsWith(prefix) ? url.slice(prefix.length) : '';
  if (!/^auth\/(social\/callback|login)\?/.test(path)) return null;
  const started = Number(localStorage.getItem(STARTED_KEY));
  if (!started || now - started > WAIT_MS) return null;
  localStorage.removeItem(STARTED_KEY);
  return `/${path}`;
}
