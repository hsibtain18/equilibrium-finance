/** Only same-app paths are allowed, so a crafted link can't send someone to another site after sign-in. */
export function safeReturnUrl(value: string | null | undefined, fallback = '/home'): string {
  if (!value || !value.startsWith('/') || value.startsWith('//') || value.includes('\\')) return fallback;
  if (value.startsWith('/auth/')) return fallback;
  return value;
}
