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
    // https scheme for the WebView. Plain HTTP is allowed in Android debug builds only (see app/src/debug).
    androidScheme: 'https',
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
