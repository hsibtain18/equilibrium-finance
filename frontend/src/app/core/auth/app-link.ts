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
const APP_HOST = 'https://usplit.app/';

/**
 * A link from an email or from Google. Google's return still has to have been started on this phone.
 * An invite can be opened any time, and lands on the screen the link names.
 */
export function incomingAppRoute(url: string, now = Date.now()): string | null {
  const social = socialReturnRoute(url, now);
  if (social) return social;
  const path = appPath(url);
  if (!/^(auth\/register|auth\/login|auth\/setup|friends\/add|home)(\?|$)/.test(path)) return null;
  return `/${path}`;
}

function appPath(url: string): string {
  if (url.startsWith(`${APP_SCHEME}://`)) return url.slice(`${APP_SCHEME}://`.length);
  if (url.startsWith(APP_HOST)) {
    const rest = url.slice(APP_HOST.length);
    return rest.startsWith('join/') ? rest.slice('join/'.length) : rest;
  }
  return '';
}

export function socialReturnRoute(url: string, now = Date.now()): string | null {
  const prefix = `${APP_SCHEME}://`;
  const path = url.startsWith(prefix) ? url.slice(prefix.length) : '';
  if (!/^auth\/(social\/callback|login)\?/.test(path)) return null;
  const started = Number(localStorage.getItem(STARTED_KEY));
  if (!started || now - started > WAIT_MS) return null;
  localStorage.removeItem(STARTED_KEY);
  return `/${path}`;
}
