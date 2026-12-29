import { t } from '../i18n/t';
export interface UserPublic {
  id: string;
  email: string;
  full_name: string | null;
  avatar_url?: string | null;
  country_code: string;
  country_name: string;
  currency_code: string;
  created_at: string;
  /** False for people who only sign in with Google. */
  has_password?: boolean;
  /** False until a password sign-up types its emailed code. Older servers leave it out. */
  email_verified?: boolean;
}

export interface CountryOption {
  code: string;
  name: string;
  currency: string;
  symbol: string;
  flag: string;
}

/** Shown when the country list has not loaded (or the API is unreachable). */
export const FALLBACK_COUNTRIES: CountryOption[] = [
  { code: 'PK', name: t('Pakistan'), currency: 'PKR', symbol: 'Rs', flag: '🇵🇰' },
  { code: 'AE', name: t('United Arab Emirates'), currency: 'AED', symbol: 'AED', flag: '🇦🇪' },
  { code: 'US', name: t('United States'), currency: 'USD', symbol: '$', flag: '🇺🇸' },
];

export interface TokenResponse {
  access_token: string;
  refresh_token: string;
  token_type: string;
}

export interface RegisterResponse {
  user: UserPublic;
  tokens: TokenResponse;
}

export interface SocialProviderPublic {
  provider_key: string;
  display_name: string;
  icon: string;
  sort_order: number;
}
