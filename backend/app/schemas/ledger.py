from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from uuid import UUID

from pydantic import BaseModel, Field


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
