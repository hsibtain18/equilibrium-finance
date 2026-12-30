from __future__ import annotations

import re

from typing import Literal

from pydantic import BaseModel, EmailStr, Field, field_validator


class DataSummary(BaseModel):
    users: int
    accounts: int
    transactions: int
    people: int
    ious: int
    groups: int
    friend_requests: int
    notifications: int


class ResetUserRequest(BaseModel):
    email: EmailStr
    # Also remove the login itself. Without it the user is kept and returned to first-login state.
    delete_account: bool = False
    # After the wipe, load the sample pack for the user's country (a "refresh").
    reload_sample: bool = False

    @field_validator("reload_sample")
    @classmethod
    def _not_both(cls, value: bool, info) -> bool:
        if value and info.data.get("delete_account"):
            raise ValueError("reload_sample can't be used together with delete_account")
        return value


class ResetUserResult(BaseModel):
    email: str
    removed: dict[str, int]
    account_deleted: bool
    sample_reloaded: bool


class PurgeTestAccountsRequest(BaseModel):
    # Matches `<prefix>*@example.com` only. Real addresses can never match.
    prefix: str = Field(min_length=2, max_length=40)
    # Nothing is deleted unless this is explicitly false.
    dry_run: bool = True

    @field_validator("prefix")
    @classmethod
    def _safe_prefix(cls, value: str) -> str:
        cleaned = value.strip().lower()
        if not re.fullmatch(r"[a-z0-9._-]{2,40}", cleaned):
            raise ValueError("prefix may only contain letters, digits, dot, dash and underscore")
        return cleaned


class PurgeTestAccountsResult(BaseModel):
    dry_run: bool
    matched: int
    emails: list[str]
    deleted: int


class SetPlanRequest(BaseModel):
    email: str
    plan: Literal["free", "plus"]
