import { Capacitor } from '@capacitor/core';

/**
 * Native-dev API host:
 * - Android emulator → 10.0.2.2 maps to host loopback
 * - iOS simulator → 127.0.0.1
 * - Physical device → set EQ_NATIVE_API_HOST or edit below to your LAN IP
 */
function nativeApiBase(): string {
  const override =
    (typeof localStorage !== 'undefined' && localStorage.getItem('eq_api_base_url')) || '';
  if (override) return override.replace(/\/$/, '');

  const platform = Capacitor.getPlatform();
  if (platform === 'android') {
    return 'http://10.0.2.2:8000/api/v1';
  }
  return 'http://127.0.0.1:8000/api/v1';
}

export const environment = {
  production: false,
  apiBaseUrl: nativeApiBase(),
};
