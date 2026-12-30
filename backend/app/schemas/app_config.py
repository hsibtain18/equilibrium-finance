from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, Field

KEY_PATTERN = r"^[a-z][a-z0-9_.-]{1,119}$"
MASK = "********"


class ConfigUpsert(BaseModel):
    """Add or replace one setting. `is_secret` is detected from the key name when left out."""

    value: str = Field(max_length=4000)
    is_secret: bool | None = None
    description: str | None = Field(default=None, max_length=300)


class ConfigCreate(ConfigUpsert):
    key: str = Field(pattern=KEY_PATTERN)


class ConfigPatch(BaseModel):
    value: str | None = Field(default=None, max_length=4000)
    is_secret: bool | None = None
    description: str | None = Field(default=None, max_length=300)


class ConfigBulkItem(ConfigCreate):
    pass


class ConfigBulk(BaseModel):
    items: list[ConfigBulkItem] = Field(min_length=1, max_length=50)


class ConfigPublic(BaseModel):
    """Secret values are never returned: `value` is masked and `has_value` says one is saved."""

    key: str
    value: str
    is_secret: bool
    has_value: bool
    description: str | None = None
    updated_at: datetime | None = None


class KnownConfigKey(BaseModel):
    key: str
    secret: bool
    used_by: str
    description: str


class GoogleConfigIn(BaseModel):
    client_id: str = Field(min_length=8, max_length=300)
    client_secret: str = Field(min_length=4, max_length=300)


class GoogleConfigStatus(BaseModel):
    """What the server will use for Google sign-in right now. The secret is never shown."""

    configured: bool
    client_id: str
    client_id_source: str
    client_secret_source: str
    redirect_uri: str


class PlanLimitsIn(BaseModel):
    enabled: bool


class PlanLimitsStatus(BaseModel):
    enabled: bool
    source: str  # "saved" by the admin, or the server's "default"
