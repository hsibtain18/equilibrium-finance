import { environment } from '../../../environments/environment';

export const API_BASE_URL = environment.apiBaseUrl;

/** The privacy policy is served by the API, outside its versioned path. */
export const PRIVACY_URL = `${API_BASE_URL.replace(/\/api\/v1\/?$/, '')}/privacy`;
