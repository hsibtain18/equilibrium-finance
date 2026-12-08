from __future__ import annotations

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, Field


class SocialProviderPublic(BaseModel):
    """Safe payload for login/register buttons (no secrets)."""

    provider_key: str
    display_name: str
    client_id: str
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


class SocialLoginRequest(BaseModel):
    provider: str = Field(min_length=2, max_length=40)
    id_token: str = Field(min_length=20)
