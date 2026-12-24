import type { CapacitorConfig } from '@capacitor/cli';

const config: CapacitorConfig = {
  appId: 'com.equilibrium.finance',
  appName: 'Equilibrium',
  webDir: 'dist/frontend/browser',
  android: {
    // Android 15 draws apps under the status and navigation bars; keep the WebView between them.
    adjustMarginsForEdgeToEdge: 'auto',
  },
  server: {
    // https scheme for the WebView; cleartext only for local/dev API hosts (see Android network_security_config).
    androidScheme: 'https',
    cleartext: true, // required for emulator → host loopback; production API must be HTTPS
  },
  plugins: {
    SplashScreen: {
      launchAutoHide: true,
      backgroundColor: '#1F6F5C',
      showSpinner: false,
    },
    LocalNotifications: {
      smallIcon: 'ic_stat_scale',
      iconColor: '#1F6F5C',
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
