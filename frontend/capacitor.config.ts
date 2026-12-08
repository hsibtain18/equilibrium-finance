import type { CapacitorConfig } from '@capacitor/cli';

const config: CapacitorConfig = {
  appId: 'com.equilibrium.finance',
  appName: 'Equilibrium',
  webDir: 'dist/frontend/browser',
  server: {
    // Allow cleartext to local API during native development (Android).
    androidScheme: 'https',
    cleartext: true,
  },
  plugins: {
    SplashScreen: {
      launchAutoHide: true,
      backgroundColor: '#111317',
      showSpinner: false,
    },
    StatusBar: {
      style: 'DARK',
    },
    Keyboard: {
      resize: 'body',
    },
  },
};

export default config;
