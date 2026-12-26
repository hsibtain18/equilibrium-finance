import { Capacitor } from '@capacitor/core';

/**
 * Native-dev API host:
 * - Android emulator → 10.0.2.2 maps to host loopback
 * - iOS simulator → 127.0.0.1
 * - Physical device → allowlisted LAN override only
 */
const ALLOWED_OVERRIDE_PREFIXES = [
  'http://10.0.2.2:',
  'http://127.0.0.1:',
  'http://localhost:',
  'http://192.168.',
  'http://10.',
  'https://',
] as const;

function isAllowedApiBase(url: string): boolean {
  return ALLOWED_OVERRIDE_PREFIXES.some((p) => url.startsWith(p));
}

function normalizeApiBase(url: string): string {
  const trimmed = url.replace(/\/$/, '');
  return trimmed.endsWith('/api/v1') ? trimmed : `${trimmed}/api/v1`;
}

function nativeApiBase(): string {
  const raw =
    (typeof localStorage !== 'undefined' && localStorage.getItem('eq_api_base_url')) || '';
  const override = raw.trim();
  if (override && isAllowedApiBase(override)) {
    return normalizeApiBase(override);
  }

  const platform = Capacitor.getPlatform();
  if (platform === 'android') {
    return 'https://equilibrium-finance-tu29.onrender.com/api/v1';
  }
  return 'https://equilibrium-finance-tu29.onrender.com/api/v1';
}

export const environment = {
  production: false,
  demoLogin: { email: 'demo@equilibrium.finance', password: 'EquilibriumDemo1!' },
  apiBaseUrl: nativeApiBase(),
};
