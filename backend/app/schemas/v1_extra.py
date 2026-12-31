from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from uuid import UUID

from pydantic import BaseModel, Field, field_validator, model_validator

from app.schemas.ledger import TransactionPublic


class TransferCreate(BaseModel):
    # Made by the app for each entry, so sending it again after a lost reply saves it once.
    client_key: str | None = Field(default=None, max_length=64)
    from_account_id: UUID
    to_account_id: UUID
    amount: Decimal = Field(gt=0)
    occurred_on: date
    note: str | None = Field(default=None, max_length=500)

    @model_validator(mode="after")
    def _different(self) -> TransferCreate:
        if self.from_account_id == self.to_account_id:
            raise ValueError("from and to accounts must differ")
        return self


class SplitLine(BaseModel):
    person_id: UUID | None = None
    user_id: UUID | None = None
    amount: Decimal | None = Field(default=None, gt=0)
    percent: Decimal | None = Field(default=None, gt=0, le=100)
    shares: int = Field(default=1, ge=1)
    is_payer: bool = False
    # Cash handed over by a co-payer. Omitted means they paid exactly their share.
    paid_amount: Decimal | None = Field(default=None, gt=0)


class ExpenseCreateV2(BaseModel):
    # Made by the app for each entry, so sending it again after a lost reply saves it once.
    client_key: str | None = Field(default=None, max_length=64)
    account_id: UUID
    category_id: UUID | None = None
    amount: Decimal = Field(gt=0)
    occurred_on: date
    note: str | None = Field(default=None, max_length=500)
    merchant: str | None = Field(default=None, max_length=160)
    tags: str | None = Field(default=None, max_length=400)
    receipt_url: str | None = Field(default=None, max_length=500)
    group_id: UUID | None = None
    split_mode: str = Field(default="exact")  # equal | exact | percent | shares
    splits: list[SplitLine] = Field(default_factory=list)
    payer_person_ids: list[UUID] = Field(default_factory=list)

    @field_validator("split_mode")
    @classmethod
    def _mode(cls, value: str) -> str:
        normalized = value.strip().lower()
        if normalized not in {"equal", "exact", "percent", "shares"}:
            raise ValueError("split_mode must be equal, exact, percent, or shares")
        return normalized


class TransactionUpdate(BaseModel):
    """A field left out stays as it is. category_id and group_id can be sent as null to clear them."""

    account_id: UUID | None = None
    category_id: UUID | None = None
    group_id: UUID | None = None
    # The whole new split. An empty list stops splitting; leaving it out keeps the split, resized to a new amount.
    split_mode: str = "exact"
    splits: list[SplitLine] | None = None
    amount: Decimal | None = Field(default=None, gt=0)
    occurred_on: date | None = None
    note: str | None = Field(default=None, max_length=500)
    merchant: str | None = Field(default=None, max_length=160)
    tags: str | None = Field(default=None, max_length=400)
    receipt_url: str | None = Field(default=None, max_length=500)

    @field_validator("split_mode")
    @classmethod
    def _mode(cls, value: str) -> str:
        return ExpenseCreateV2._mode(value)


class TransactionEditPublic(BaseModel):
    id: UUID
    change_summary: str
    edited_by: UUID
    created_at: datetime

    model_config = {"from_attributes": True}


class PersonCreate(BaseModel):
    display_name: str = Field(min_length=1, max_length=120)
    email: str | None = Field(default=None, max_length=320)
    phone: str | None = Field(default=None, max_length=32)
    invite: bool = False

    @field_validator("display_name")
    @classmethod
    def _name(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("display_name is required")
        return cleaned


class PersonPublic(BaseModel):
    id: UUID
    display_name: str
    email: str | None
    phone: str | None
    status: str
    linked_user_id: UUID | None
    avatar_url: str | None = None
    created_at: datetime

    model_config = {"from_attributes": True}


class IouCreate(BaseModel):
    person_id: UUID
    direction: str
    amount: Decimal = Field(gt=0)
    note: str | None = Field(default=None, max_length=500)

    @field_validator("direction")
    @classmethod
    def _dir(cls, value: str) -> str:
        normalized = value.strip().lower()
        if normalized not in {"they_owe", "i_owe"}:
            raise ValueError("direction must be they_owe or i_owe")
        return normalized


class IouPublic(BaseModel):
    id: UUID
    person_id: UUID
    person_name: str | None = None
    avatar_url: str | None = None
    direction: str
    amount: Decimal
    remaining_amount: Decimal
    currency_code: str
    note: str | None
    status: str
    transaction_id: UUID | None = None
    created_at: datetime

    model_config = {"from_attributes": True}


class FriendRecordedDebt(BaseModel):
    """What a friend's own ledger says the current user owes, beyond what the user already recorded."""

    person_id: UUID
    person_name: str
    avatar_url: str | None = None
    amount: Decimal
    currency_code: str


class TransactionTotals(BaseModel):
    count: int
    net: Decimal


class SettleIou(BaseModel):
    amount: Decimal = Field(gt=0)
    note: str | None = Field(default=None, max_length=500)


class GroupCreate(BaseModel):
    name: str = Field(min_length=1, max_length=160)
    group_type: str = Field(default="trip")
    member_person_ids: list[UUID] = Field(default_factory=list)

    @field_validator("group_type")
    @classmethod
    def _type(cls, value: str) -> str:
        normalized = value.strip().lower()
        if normalized not in {"trip", "household", "group"}:
            raise ValueError("group_type must be trip, household, or group")
        return normalized


class GroupPublic(BaseModel):
    id: UUID
    name: str
    group_type: str
    status: str
    member_count: int = 0
    created_at: datetime

    model_config = {"from_attributes": True}


class BudgetCreate(BaseModel):
    category_id: UUID
    year: int = Field(ge=2000, le=2100)
    month: int = Field(ge=1, le=12)
    limit_amount: Decimal = Field(gt=0)


class BudgetPublic(BaseModel):
    id: UUID
    category_id: UUID
    category_name: str | None = None
    year: int
    month: int
    limit_amount: Decimal
    spent_amount: Decimal = Decimal("0.00")
    progress_pct: float = 0.0
    warning: bool = False
    currency_code: str

    model_config = {"from_attributes": True}


class SavingsCreate(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    target_amount: Decimal = Field(gt=0)
    current_amount: Decimal = Field(default=Decimal("0.00"), ge=0)


class SavingsContribute(BaseModel):
    amount: Decimal = Field(gt=0)


class SavingsUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    target_amount: Decimal | None = Field(default=None, gt=0)


class SavingsPublic(BaseModel):
    id: UUID
    name: str
    target_amount: Decimal
    current_amount: Decimal
    progress_pct: float = 0.0
    currency_code: str
    created_at: datetime

    model_config = {"from_attributes": True}


class NotificationPublic(BaseModel):
    id: UUID
    title: str
    body: str
    kind: str
    is_read: bool
    created_at: datetime

    model_config = {"from_attributes": True}


class OfflineDraftCreate(BaseModel):
    payload_json: str = Field(min_length=2, max_length=20_000)


class OfflineDraftPublic(BaseModel):
    id: UUID
    payload_json: str
    status: str
    created_at: datetime

    model_config = {"from_attributes": True}


class PushRegister(BaseModel):
    """endpoint is the phone's Firebase token."""

    endpoint: str = Field(min_length=8, max_length=1000)
    lang: str = Field(default="en", max_length=8)


class PushUnregister(BaseModel):
    endpoint: str = Field(min_length=8, max_length=1000)


class SettingsPublic(BaseModel):
    hide_balances: bool = False
    display_name: str | None = None
    phone: str | None = None
    city: str | None = None
    email: str | None = None


class SettingsUpdate(BaseModel):
    hide_balances: bool | None = None
    display_name: str | None = Field(default=None, max_length=120)
    phone: str | None = Field(default=None, max_length=32)
    city: str | None = Field(default=None, max_length=80)


class InvitePublic(BaseModel):
    id: UUID
    person_id: UUID
    person_name: str | None = None
    channel: str
    target: str
    status: str
    token: str
    created_at: datetime

    model_config = {"from_attributes": True}


class GroupMemberPublic(BaseModel):
    id: UUID
    role: str
    user_id: UUID | None
    person_id: UUID | None
    display_name: str | None = None
    avatar_url: str | None = None


class GroupBalancePublic(BaseModel):
    person_id: UUID | None = None
    user_id: UUID | None = None
    display_name: str
    avatar_url: str | None = None
    net_amount: Decimal


class GroupPoolMember(BaseModel):
    person_id: UUID | None = None
    user_id: UUID | None = None
    display_name: str
    avatar_url: str | None = None
    share: Decimal
    paid: Decimal


class GroupPool(BaseModel):
    total_spent: Decimal
    expense_count: int
    average_per_member: Decimal
    your_share: Decimal
    you_paid: Decimal
    members: list[GroupPoolMember]


class GroupDetailPublic(BaseModel):
    id: UUID
    name: str
    group_type: str
    status: str
    members: list[GroupMemberPublic]
    expenses: list[TransactionPublic]
    balances: list[GroupBalancePublic]
    pool: GroupPool | None = None
    created_at: datetime


class GroupSettle(BaseModel):
    note: str | None = Field(default=None, max_length=500)
