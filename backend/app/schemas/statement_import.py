from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

Direction = Literal["in", "out"]


class StatementRow(BaseModel):
    occurred_on: date
    description: str
    merchant: str | None = None
    amount: Decimal
    direction: Direction  # in = credit, out = debit
    is_transfer: bool = False  # between the person's own accounts, such as paying a card bill
    other_account_id: UUID | None = None
    category_id: UUID | None = None
    new_category: str | None = None  # suggested, but the person has no such category yet
    duplicate: bool = False
    unsure: bool = False  # the statement didn't say which way the money went


class StatementColumn(BaseModel):
    index: int
    title: str
    samples: list[str]


class StatementPreview(BaseModel):
    """What was found in the file. Nothing is saved yet."""

    rows: list[StatementRow]
    date_from: date | None = None
    date_to: date | None = None
    closing_balance: Decimal | None = None
    balance_checked: bool = False
    balance_errors: int = 0
    totals_match: bool | None = None
    day_first: bool = True
    dates_unclear: bool = False
    columns: list[StatementColumn] = []  # filled when the person has to say which column is which


class ImportRow(BaseModel):
    occurred_on: date
    description: str = Field(default="", max_length=300)
    merchant: str | None = Field(default=None, max_length=160)
    amount: Decimal = Field(gt=0, max_digits=14, decimal_places=2)
    direction: Direction
    is_transfer: bool = False
    other_account_id: UUID | None = None
    category_id: UUID | None = None
    new_category: str | None = Field(default=None, max_length=80)


class StatementImportCreate(BaseModel):
    client_key: str = Field(min_length=8, max_length=64)
    account_id: UUID
    file_name: str = Field(default="", max_length=160)
    # statement: use the closing balance printed on it. add: change the balance by these entries. keep: leave it.
    balance: Literal["statement", "add", "keep"] = "keep"
    closing_balance: Decimal | None = Field(default=None, max_digits=14, decimal_places=2)
    rows: list[ImportRow] = Field(min_length=1, max_length=5000)


class StatementImportPublic(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    account_id: UUID
    file_name: str
    date_from: date
    date_to: date
    saved: int
    money_in: Decimal
    money_out: Decimal
    created_at: datetime


class StatementImportUndone(BaseModel):
    removed: int
    kept: int  # split with friends since, so left alone
