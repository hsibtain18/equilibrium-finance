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

    app_name: str = Field(default="Equilibrium Finance", alias="APP_NAME")
    app_env: str = Field(default="development", alias="APP_ENV")
    api_prefix: str = Field(default="/api/v1", alias="API_PREFIX")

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

    # Protects POST/PATCH /auth/social-providers (not for end users)
    admin_api_key: str = Field(default="", alias="ADMIN_API_KEY")

    # Only honor X-Forwarded-For when the API sits behind a trusted reverse proxy.
    trust_proxy_headers: bool = Field(default=False, alias="TRUST_PROXY_HEADERS")

    # Outgoing email (invites, friend requests, shared-expense alerts). Leave SMTP_HOST empty to
    # disable delivery: messages are logged + kept in an in-memory outbox and marked not_configured.
    smtp_host: str = Field(default="", alias="SMTP_HOST")
    smtp_port: int = Field(default=587, alias="SMTP_PORT")
    smtp_user: str = Field(default="", alias="SMTP_USER")
    smtp_password: str = Field(default="", alias="SMTP_PASSWORD")
    smtp_from: str = Field(default="Equilibrium Finance <no-reply@localhost>", alias="SMTP_FROM")
    smtp_starttls: bool = Field(default=True, alias="SMTP_STARTTLS")
    smtp_use_ssl: bool = Field(default=False, alias="SMTP_USE_SSL")
    smtp_timeout_seconds: float = Field(default=10.0, alias="SMTP_TIMEOUT_SECONDS")
    # Public URL of the web app; used for links inside emails.
    app_base_url: str = Field(default="http://localhost:4200", alias="APP_BASE_URL")

    # Local LLM (Ollama) for AI text → expense draft. Keep on the same host as FastAPI.
    llm_enabled: bool = Field(default=True, alias="LLM_ENABLED")
    llm_base_url: str = Field(default="http://127.0.0.1:11434", alias="LLM_BASE_URL")
    # Lightest Ollama model that still handles short PKR expense → JSON reliably.
    llm_model: str = Field(default="qwen2.5:1.5b", alias="LLM_MODEL")
    llm_timeout_seconds: float = Field(default=45.0, alias="LLM_TIMEOUT_SECONDS")
    llm_fallback_heuristic: bool = Field(default=True, alias="LLM_FALLBACK_HEURISTIC")

    @field_validator("database_url", mode="before")
    @classmethod
    def _normalize_db_url(cls, value: object) -> object:
        if isinstance(value, str):
            return normalize_database_url(value)
        return value

    @property
    def is_production(self) -> bool:
        return self.app_env.strip().lower() in {"production", "prod"}

    @property
    def cors_origins(self) -> list[str]:
        return [part.strip() for part in self.cors_origins_csv.split(",") if part.strip()]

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
