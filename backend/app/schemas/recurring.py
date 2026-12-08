from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field, model_validator

Frequency = Literal["daily", "weekly", "monthly", "yearly"]
TxnType = Literal["expense", "income"]


class RecurringCreate(BaseModel):
    account_id: UUID
    category_id: UUID | None = None
    txn_type: TxnType = "expense"
    amount: Decimal = Field(gt=0)
    note: str | None = Field(default=None, max_length=500)
    merchant: str | None = Field(default=None, max_length=160)
    frequency: Frequency
    interval: int = Field(default=1, ge=1, le=24)
    start_on: date
    end_on: date | None = None

    @model_validator(mode="after")
    def _end_after_start(self) -> RecurringCreate:
        if self.end_on and self.end_on < self.start_on:
            raise ValueError("end_on must be on or after start_on")
        return self


class RecurringUpdate(BaseModel):
    account_id: UUID | None = None
    category_id: UUID | None = None
    amount: Decimal | None = Field(default=None, gt=0)
    note: str | None = Field(default=None, max_length=500)
    merchant: str | None = Field(default=None, max_length=160)
    frequency: Frequency | None = None
    interval: int | None = Field(default=None, ge=1, le=24)
    end_on: date | None = None
    is_active: bool | None = None


class RecurringPublic(BaseModel):
    id: UUID
    account_id: UUID
    account_name: str | None = None
    category_id: UUID | None
    category_name: str | None = None
    txn_type: str
    amount: Decimal
    currency_code: str
    note: str | None
    merchant: str | None
    frequency: str
    interval: int
    start_on: date
    end_on: date | None
    next_run_on: date
    is_active: bool
    created_at: datetime

    model_config = {"from_attributes": True}


class RecurringRunResult(BaseModel):
    created: int
    rules_processed: int
