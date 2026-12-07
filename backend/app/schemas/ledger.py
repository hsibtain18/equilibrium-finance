from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from uuid import UUID

from pydantic import BaseModel, Field, field_validator


class AccountCreate(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    account_type: str = Field(description="cash | bank | wallet | credit")
    currency_code: str = Field(default="PKR", min_length=3, max_length=3)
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
    def _validate_currency(cls, value: str) -> str:
        return value.strip().upper()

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
    account_id: UUID
    category_id: UUID | None = None
    amount: Decimal = Field(gt=0)
    occurred_on: date
    note: str | None = Field(default=None, max_length=500)
    merchant: str | None = Field(default=None, max_length=160)


class TransactionPublic(BaseModel):
    id: UUID
    account_id: UUID
    category_id: UUID | None
    txn_type: str
    amount: Decimal
    currency_code: str
    occurred_on: date
    note: str | None
    merchant: str | None
    category_name: str | None = None
    account_name: str | None = None
    created_at: datetime

    model_config = {"from_attributes": True}


class HomeSummary(BaseModel):
    spendable_today: Decimal = Field(description="Sum of cash/bank/wallet balances in PKR")
    currency_code: str = "PKR"
    accounts: list[AccountPublic]
    recent_transactions: list[TransactionPublic]
