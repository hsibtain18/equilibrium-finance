from functools import lru_cache

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


def normalize_database_url(url: str) -> str:
    """Prefer psycopg3 SQLAlchemy dialect; keep query params (e.g. sslmode)."""
    if url.startswith("postgresql://"):
        return "postgresql+psycopg://" + url.removeprefix("postgresql://")
    if url.startswith("postgres://"):
        return "postgresql+psycopg://" + url.removeprefix("postgres://")
    return url


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=(".env", "../.env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = Field(default="USplit", alias="APP_NAME")
    app_env: str = Field(default="development", alias="APP_ENV")
    api_prefix: str = Field(default="/api/v1", alias="API_PREFIX")
    # Render sets RENDER=true on every service it runs.
    on_render: bool = Field(default=False, alias="RENDER")

    secret_key: str = Field(default="dev-only-change-me", alias="SECRET_KEY")
    access_token_expire_minutes: int = Field(default=15, alias="ACCESS_TOKEN_EXPIRE_MINUTES")
    refresh_token_expire_days: int = Field(default=14, alias="REFRESH_TOKEN_EXPIRE_DAYS")

    cors_origins_csv: str = Field(
        default="http://localhost:4200",
        alias="CORS_ORIGINS",
    )

    database_url: str = Field(
        default="postgresql+psycopg://equilibrium:equilibrium_dev_only@localhost:5432/equilibrium",
        alias="DATABASE_URL",
    )

    # Protects POST/PATCH /auth/social-providers and /admin/config (not for end users)
    admin_api_key: str = Field(default="", alias="ADMIN_API_KEY")
    # Encrypts secret values saved through /admin/config. Falls back to SECRET_KEY when empty.
    # Changing it makes already-saved secrets unreadable, so set it once and keep it.
    config_encryption_key: str = Field(default="", alias="CONFIG_ENCRYPTION_KEY")

    # Only honor X-Forwarded-For when the API sits behind a trusted reverse proxy.
    trust_proxy_headers: bool = Field(default=False, alias="TRUST_PROXY_HEADERS")

    # Hourly job that posts recurring payments.
    scheduler_enabled: bool = Field(default=True, alias="SCHEDULER_ENABLED")

    # Outgoing email (invites, friend requests, shared-expense alerts). Leave SMTP_HOST empty to
    # disable delivery: messages are logged + kept in an in-memory outbox and marked not_configured.
    # Sends over HTTPS instead of SMTP. SMTP_FROM must be a sender you verified with Brevo.
    brevo_api_key: str = Field(default="", alias="BREVO_API_KEY")
    smtp_host: str = Field(default="", alias="SMTP_HOST")
    smtp_port: int = Field(default=587, alias="SMTP_PORT")
    smtp_user: str = Field(default="", alias="SMTP_USER")
    smtp_password: str = Field(default="", alias="SMTP_PASSWORD")
    smtp_from: str = Field(default="USplit <no-reply@usplit.app>", alias="SMTP_FROM")
    smtp_starttls: bool = Field(default=True, alias="SMTP_STARTTLS")
    smtp_use_ssl: bool = Field(default=False, alias="SMTP_USE_SSL")
    smtp_timeout_seconds: float = Field(default=10.0, alias="SMTP_TIMEOUT_SECONDS")
    # Phone notifications: the Firebase service account key, as JSON or base64 of it. Empty turns them off.
    # It holds a private key, so it is set on the server only and never committed.
    firebase_service_account_json: str = Field(default="", alias="FIREBASE_SERVICE_ACCOUNT_JSON")

    # Public URL of the web app; used for links inside emails and the social-login return.
    app_base_url: str = Field(default="http://localhost:4200", alias="APP_BASE_URL")
    # Public URL of this API. Google's redirect must match it exactly.
    # Leave empty locally and the request host is used.
    api_public_url: str = Field(default="", alias="API_PUBLIC_URL")
    # Used only on the server (redirect flow). Never sent to the frontend.
    google_client_id: str = Field(default="", alias="GOOGLE_CLIENT_ID")
    google_client_secret: str = Field(default="", alias="GOOGLE_CLIENT_SECRET")

    # Local LLM (Ollama) for AI text → expense draft. Keep on the same host as FastAPI.
    llm_enabled: bool = Field(default=True, alias="LLM_ENABLED")
    llm_base_url: str = Field(default="http://127.0.0.1:11434", alias="LLM_BASE_URL")
    # Lightest Ollama model that still handles short PKR expense → JSON reliably.
    llm_model: str = Field(default="qwen2.5:1.5b", alias="LLM_MODEL")
    llm_timeout_seconds: float = Field(default=45.0, alias="LLM_TIMEOUT_SECONDS")
    llm_fallback_heuristic: bool = Field(default=True, alias="LLM_FALLBACK_HEURISTIC")
    # "ollama" = local model (free). "openai" = any OpenAI-compatible hosted API (paid), e.g. the
    # Hugging Face router https://router.huggingface.co/v1 with an HF token as LLM_API_KEY.
    llm_provider: str = Field(default="ollama", alias="LLM_PROVIDER")
    llm_api_key: str = Field(default="", alias="LLM_API_KEY")
    llm_max_output_tokens: int = Field(default=700, alias="LLM_MAX_OUTPUT_TOKENS")
    # Extra JSON merged into every hosted request body (provider-specific switches, e.g. thinking off).
    llm_extra_body: str = Field(default="", alias="LLM_EXTRA_BODY")
    # Paid-model budget per person: N queries in any rolling window. Local Ollama is not limited
    # unless AI_QUOTA_ENFORCE=true.
    ai_quota_limit: int = Field(default=3, alias="AI_QUOTA_LIMIT")
    ai_quota_limit_plus: int = Field(default=50, alias="AI_QUOTA_LIMIT_PLUS")
    # Free plan limits on trips, budgets and so on (services/plan.py). Off until Plus can be bought;
    # PUT /admin/config/plan-limits switches them without a redeploy.
    plan_limits_enforce: bool = Field(default=False, alias="PLAN_LIMITS_ENFORCE")
    ai_quota_window_hours: int = Field(default=24, alias="AI_QUOTA_WINDOW_HOURS")
    ai_quota_enforce: bool | None = Field(default=None, alias="AI_QUOTA_ENFORCE")
    ai_plan_max_actions: int = Field(default=8, alias="AI_PLAN_MAX_ACTIONS")

    @field_validator("database_url", mode="before")
    @classmethod
    def _normalize_db_url(cls, value: object) -> object:
        if isinstance(value, str):
            return normalize_database_url(value)
        return value

    @property
    def llm_is_hosted(self) -> bool:
        return self.llm_provider.strip().lower() in {"openai", "hosted", "huggingface"}

    @property
    def ai_quota_enforced(self) -> bool:
        if self.ai_quota_limit <= 0:
            return False
        if self.ai_quota_enforce is not None:
            return self.ai_quota_enforce
        return self.llm_is_hosted

    @property
    def is_production(self) -> bool:
        return self.app_env.strip().lower() in {"production", "prod"}

    @property
    def cors_origins(self) -> list[str]:
        configured = [part.strip() for part in self.cors_origins_csv.split(",") if part.strip()]
        # The installed app's WebView sends these origins (Capacitor Android and iOS). They carry no
        # cookies; the API uses bearer tokens, so allowing them adds no cross-site risk.
        native = ["https://localhost", "http://localhost", "capacitor://localhost"]
        return configured + [origin for origin in native if origin not in configured]

    def assert_secure_for_runtime(self) -> None:
        """Refuse to boot production (or any non-dev) with the default JWT secret."""
        weak = self.secret_key.strip() in {"", "dev-only-change-me", "change-me-to-a-long-random-string"}
        if weak and (self.is_production or self.app_env.strip().lower() not in {"development", "dev", "test"}):
            raise RuntimeError(
                "SECRET_KEY is missing or still the insecure default. "
                "Set a long random SECRET_KEY before starting the API."
            )
        if self.is_production and weak:
            raise RuntimeError("SECRET_KEY must be set for production.")


@lru_cache
def get_settings() -> Settings:
    cfg = Settings()
    cfg.assert_secure_for_runtime()
    return cfg


settings = get_settings()
