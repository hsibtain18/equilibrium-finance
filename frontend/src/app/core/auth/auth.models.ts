export interface UserPublic {
  id: string;
  email: string;
  full_name: string | null;
  created_at: string;
}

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
  client_id: string;
  icon: string;
  sort_order: number;
}
