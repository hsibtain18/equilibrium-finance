from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from uuid import UUID

from pydantic import BaseModel, Field, field_validator


class AccountCreate(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    account_type: str = Field(description="cash | bank | wallet | credit")
    # Optional: a profile has exactly one currency, so this is filled in (and checked) server-side.
    currency_code: str | None = Field(default=None, min_length=3, max_length=3)
    opening_balance: Decimal = Field(default=Decimal("0.00"))

    @field_validator("account_type")
    @classmethod
    def _validate_type(cls, value: str) -> str:
        allowed = {"cash", "bank", "wallet", "credit"}
        normalized = value.strip().lower()
        if normalized not in allowed:
            raise ValueError(f"account_type must be one of {sorted(allowed)}")
        return normalized

    @field_validator("currency_code")
    @classmethod
    def _validate_currency(cls, value: str | None) -> str | None:
        return value.strip().upper() if value else None

    @field_validator("name")
    @classmethod
    def _validate_name(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("name is required")
        return cleaned


class AccountPublic(BaseModel):
    id: UUID
    name: str
    account_type: str
    currency_code: str
    balance: Decimal
    created_at: datetime

    model_config = {"from_attributes": True}


class CategoryPublic(BaseModel):
    id: UUID
    name: str
    kind: str
    icon: str | None

    model_config = {"from_attributes": True}


class ExpenseCreate(BaseModel):
    # Made by the app for each entry, so sending it again after a lost reply saves it once.
    client_key: str | None = Field(default=None, max_length=64)
    account_id: UUID
    category_id: UUID | None = None
    amount: Decimal = Field(gt=0)
    occurred_on: date
    note: str | None = Field(default=None, max_length=500)
    merchant: str | None = Field(default=None, max_length=160)


class TransactionCreate(BaseModel):
    # Made by the app for each entry, so sending it again after a lost reply saves it once.
    client_key: str | None = Field(default=None, max_length=64)
    txn_type: str
    account_id: UUID
    category_id: UUID | None = None
    amount: Decimal = Field(gt=0)
    occurred_on: date
    note: str | None = Field(default=None, max_length=500)
    merchant: str | None = Field(default=None, max_length=160)

    @field_validator("txn_type")
    @classmethod
    def _validate_txn_type(cls, value: str) -> str:
        normalized = value.strip().lower()
        if normalized not in {"expense", "income"}:
            raise ValueError("txn_type must be expense or income")
        return normalized


class CategoryCreate(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    kind: str
    icon: str | None = Field(default=None, max_length=40)

    @field_validator("kind")
    @classmethod
    def _validate_kind(cls, value: str) -> str:
        normalized = value.strip().lower()
        if normalized not in {"expense", "income"}:
            raise ValueError("kind must be expense or income")
        return normalized

    @field_validator("name")
    @classmethod
    def _validate_name(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("name is required")
        return cleaned


class SplitPerson(BaseModel):
    name: str
    avatar_url: str | None = None


class TransactionPublic(BaseModel):
    id: UUID
    account_id: UUID
    transfer_account_id: UUID | None = None
    category_id: UUID | None
    group_id: UUID | None = None
    txn_type: str
    amount: Decimal
    currency_code: str
    occurred_on: date
    note: str | None
    merchant: str | None
    tags: str | None = None
    receipt_url: str | None = None
    category_name: str | None = None
    account_name: str | None = None
    # Friends the expense is split with.
    split_people: list[SplitPerson] = Field(default_factory=list)
    # False when a friend added it: you can open it, only they can change it.
    can_edit: bool = True
    added_by: str | None = None
    created_at: datetime

    model_config = {"from_attributes": True}


class HomeSummary(BaseModel):
    spendable_today: Decimal = Field(description="Sum of cash/bank/wallet balances in the profile currency")
    currency_code: str = "PKR"
    accounts: list[AccountPublic]
    recent_transactions: list[TransactionPublic]
