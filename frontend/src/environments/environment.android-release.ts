/** Release Android app, for real users: deployed API, empty sign-in form. */
export const environment = {
  production: true,
  demoLogin: null as { email: string; password: string } | null,
  apiBaseUrl: 'https://equilibrium-finance-tu29.onrender.com/api/v1',
};
