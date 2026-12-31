import { HttpContext, HttpContextToken } from '@angular/common/http';

const QUIET = new HttpContextToken(() => false);

/** For requests the app sends by itself: a refusal must not open the popup on someone who did nothing. */
export const quietSampleLock = (): HttpContext => new HttpContext().set(QUIET, true);
export const isQuiet = (context: HttpContext): boolean => context.get(QUIET);
