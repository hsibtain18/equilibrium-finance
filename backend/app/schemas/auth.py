from __future__ import annotations

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, EmailStr, Field, field_validator

from app.core.countries import normalize_country


class RegisterRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=10, max_length=128)
    full_name: str | None = Field(default=None, max_length=120)
    country_code: str = Field(default="PK", min_length=2, max_length=2)

    @field_validator("country_code")
    @classmethod
    def _country(cls, value: str) -> str:
        return normalize_country(value)


class LoginRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=128)


class RefreshRequest(BaseModel):
    refresh_token: str = Field(min_length=20, max_length=256)


class LogoutRequest(BaseModel):
    refresh_token: str | None = Field(default=None, min_length=20, max_length=256)


class TokenResponse(BaseModel):
    access_token: str
    refresh_token: str
    token_type: str = "bearer"


class UserPublic(BaseModel):
    id: UUID
    email: EmailStr
    full_name: str | None
    avatar_url: str | None = None
    country_code: str = "PK"
    country_name: str = "Pakistan"
    currency_code: str = "PKR"
    created_at: datetime
    has_password: bool = True
    email_verified: bool = True

    model_config = {"from_attributes": True}


class RegisterResponse(BaseModel):
    user: UserPublic
    tokens: TokenResponse


class SetCountryRequest(BaseModel):
    country_code: str = Field(min_length=2, max_length=2)

    @field_validator("country_code")
    @classmethod
    def _country(cls, value: str) -> str:
        return normalize_country(value)


class CountryOption(BaseModel):
    code: str
    name: str
    currency: str
    symbol: str
    flag: str


class VerifyEmailRequest(BaseModel):
    code: str = Field(min_length=6, max_length=12)


class ForgotPasswordRequest(BaseModel):
    email: EmailStr


class ResetPasswordRequest(BaseModel):
    email: EmailStr
    code: str = Field(min_length=6, max_length=12)
    new_password: str = Field(min_length=10, max_length=128)
