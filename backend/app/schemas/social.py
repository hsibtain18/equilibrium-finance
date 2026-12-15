from __future__ import annotations

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, Field, field_validator

from app.core.countries import normalize_country


class SocialProviderPublic(BaseModel):
    """Safe payload for login/register buttons. No client id and no secret."""

    provider_key: str
    display_name: str
    icon: str
    sort_order: int


class SocialProviderAdmin(BaseModel):
    id: UUID
    provider_key: str
    display_name: str
    client_id: str
    has_secret: bool
    icon: str
    enabled: bool
    sort_order: int
    created_at: datetime
    updated_at: datetime


class SocialProviderUpsert(BaseModel):
    provider_key: str = Field(min_length=2, max_length=40, pattern=r"^[a-z][a-z0-9_-]*$")
    display_name: str = Field(min_length=1, max_length=80)
    client_id: str = Field(min_length=8, max_length=320)
    client_secret: str | None = Field(default=None, max_length=500)
    icon: str = Field(default="link", max_length=40)
    enabled: bool = True
    sort_order: int = 0


class SocialProviderPatch(BaseModel):
    display_name: str | None = Field(default=None, max_length=80)
    client_id: str | None = Field(default=None, max_length=320)
    client_secret: str | None = Field(default=None, max_length=500)
    icon: str | None = Field(default=None, max_length=40)
    enabled: bool | None = None
    sort_order: int | None = None


class SocialExchangeRequest(BaseModel):
    """One-time code from the OAuth redirect, exchanged for app tokens."""

    code: str = Field(min_length=20, max_length=200)


class SocialLoginRequest(BaseModel):
    provider: str = Field(min_length=2, max_length=40)
    id_token: str = Field(min_length=20)
    # Only used when this sign-in creates a brand-new profile; an existing profile keeps its country.
    country_code: str = Field(default="PK", min_length=2, max_length=2)

    @field_validator("country_code")
    @classmethod
    def _country(cls, value: str) -> str:
        return normalize_country(value)
