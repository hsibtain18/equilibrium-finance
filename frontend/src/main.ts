import { loadLanguage } from './app/core/i18n/t';
import { registerAppLocale } from './app/core/locale';

registerAppLocale();

// The app is imported only once the texts are in, because some of them are looked up on import.
loadLanguage()
  .then(() => import('./app/bootstrap'))
  .then((app) => app.start())
  .catch((err) => console.error(err));
