from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from uuid import UUID

from pydantic import BaseModel, Field, field_validator

from app.schemas.v1_extra import PersonPublic


class HistoryEvent(BaseModel):
    # split | iou | settlement | shared_by_them
    kind: str
    at: datetime
    title: str
    detail: str | None = None
    amount: Decimal
    # they_owe (they owe you) | i_owe (you owe them)
    direction: str | None = None
    transaction_id: UUID | None = None
    iou_id: UUID | None = None
    remaining: Decimal | None = None
    status: str | None = None


class PersonHistory(BaseModel):
    person: PersonPublic
    they_owe: Decimal
    i_owe: Decimal
    net: Decimal
    open_count: int
    # What this friend has recorded as owed to them, in their own ledger. Informational only.
    they_recorded: Decimal = Decimal("0")
    events: list[HistoryEvent]


class ReminderPreview(BaseModel):
    """What a reminder says. `text` is the WhatsApp message with the grid inside a monospace block."""

    count: int
    total: Decimal
    currency_code: str
    title: str
    lines: list[str]
    text: str


class ReminderResult(BaseModel):
    sent: bool
    count: int
    total: Decimal
    currency_code: str
    title: str
    lines: list[str]


class PersonSettle(BaseModel):
    amount: Decimal = Field(gt=0)
    direction: str = "they_owe"
    note: str | None = Field(default=None, max_length=500)

    @field_validator("direction")
    @classmethod
    def _dir(cls, value: str) -> str:
        normalized = value.strip().lower()
        if normalized not in {"they_owe", "i_owe"}:
            raise ValueError("direction must be they_owe or i_owe")
        return normalized


class SplitLinePublic(BaseModel):
    person_id: UUID | None
    name: str
    is_you: bool = False
    avatar_url: str | None = None
    # The person who added the expense and paid the bill.
    is_owner: bool = False
    share_type: str = "equal"
    shares: int = 1
    is_payer: bool = False
    amount: Decimal
    paid: Decimal
    owes: Decimal
    # open | settled | none
    iou_status: str = "none"
    iou_remaining: Decimal = Decimal("0")
    iou_direction: str | None = None
