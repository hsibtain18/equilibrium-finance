import type { CapacitorConfig } from '@capacitor/cli';

const config: CapacitorConfig = {
  appId: 'com.equilibrium.finance',
  appName: 'Equilibrium',
  webDir: 'dist/frontend/browser',
  server: {
    // https scheme for the WebView; cleartext only for local/dev API hosts (see Android network_security_config).
    androidScheme: 'https',
    cleartext: true, // required for emulator → host loopback; production API must be HTTPS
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
