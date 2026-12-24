export const environment = {
  production: true,
  demoLogin: null as { email: string; password: string } | null,
  /** Override at build time or point at your deployed API. */
  apiBaseUrl: 'https://api.equilibrium.finance/api/v1',
};
