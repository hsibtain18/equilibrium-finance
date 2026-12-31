import type { CapacitorConfig } from '@capacitor/cli';

const config: CapacitorConfig = {
  appId: 'com.equilibrium.finance',
  appName: 'USplit',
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
      smallIcon: 'ic_stat_usplit',
      iconColor: '#1F6F5C',
    },
    PushNotifications: {
      // Show server alerts while the app is open too.
      presentationOptions: ['alert', 'sound'],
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
