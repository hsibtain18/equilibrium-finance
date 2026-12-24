/** Installed Android app: talks to the deployed API over HTTPS. */
export const environment = {
  production: true,
  /** The demo APK signs in with the shared account. Release builds use environment.android-release.ts. */
  demoLogin: { email: 'demo@equilibrium.finance', password: 'EquilibriumDemo1!' },
  apiBaseUrl: 'https://equilibrium-finance-tu29.onrender.com/api/v1',
};
