"""The JSON a single AI query turns into: an ordered list of actions that can refer to each other."""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from typing import Annotated, Any, Literal, Union
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

SELF_NAMES = frozenset({"me", "i", "myself", "self", "mine"})


def is_self(name: str | None) -> bool:
    return (name or "").strip().lower() in SELF_NAMES


class SplitPart(BaseModel):
    person: str = Field(min_length=1, max_length=120)
    percent: Decimal | None = Field(default=None, gt=0, le=100)
    amount: Decimal | None = Field(default=None, gt=0)
    shares: int | None = Field(default=None, ge=1)

    @model_validator(mode="before")
    @classmethod
    def _from_name(cls, value: Any) -> Any:
        return {"person": value} if isinstance(value, str) else value


class SplitSpec(BaseModel):
    """Who shares the bill and how. Amounts are worked out in code unless the user stated them."""

    mode: Literal["equal", "percent", "exact", "shares"] = "equal"
    parts: list[SplitPart] = Field(default_factory=list, max_length=20)


class _Action(BaseModel):
    model_config = ConfigDict(extra="ignore")
    ref: str | None = Field(default=None, max_length=40)


class CreateAccount(_Action):
    type: Literal["create_account"]
    name: str = Field(min_length=1, max_length=120)
    account_type: Literal["cash", "bank", "wallet", "credit"] = "bank"
    currency: str = Field(default="PKR", min_length=3, max_length=3)
    opening_balance: Decimal | None = None

    @field_validator("account_type", mode="before")
    @classmethod
    def _type(cls, value: Any) -> Any:
        text = str(value or "bank").strip().lower()
        return "credit" if text in {"card", "credit_card", "creditcard"} else text

    @field_validator("currency", mode="before")
    @classmethod
    def _currency(cls, value: Any) -> Any:
        return str(value or "PKR").strip().upper()


class CreateTrip(_Action):
    type: Literal["create_trip"]
    name: str = Field(min_length=1, max_length=160)
    members: list[str] = Field(default_factory=list, max_length=20)


class AddTransaction(_Action):
    type: Literal["add_transaction"]
    kind: Literal["expense", "income"] = "expense"
    account: str | None = Field(default=None, max_length=120)
    account_ref: str | None = Field(default=None, max_length=40)
    trip: str | None = Field(default=None, max_length=160)
    trip_ref: str | None = Field(default=None, max_length=40)
    amount: Decimal = Field(gt=0)
    category: str | None = Field(default=None, max_length=120)
    merchant: str | None = Field(default=None, max_length=160)
    note: str | None = Field(default=None, max_length=500)
    occurred_on: date | None = None
    paid_by: str = Field(default="me", max_length=120)
    split: SplitSpec | None = None

    @model_validator(mode="before")
    @classmethod
    def _legacy_split(cls, value: Any) -> Any:
        """Accept the flat form `split_mode` + `split_with` too (the 'me' share is implied)."""
        if not isinstance(value, dict) or value.get("split"):
            return value
        mode = str(value.get("split_mode") or "").strip().lower()
        with_ = value.get("split_with")
        if mode in {"", "none"} or not with_:
            return value
        parts = [{"person": "me"}, *[{"person": p} for p in with_ if str(p).strip()]]
        return {**value, "split": {"mode": mode, "parts": parts}}


class AddTransfer(_Action):
    type: Literal["add_transfer"]
    from_account: str | None = None
    from_account_ref: str | None = None
    to_account: str | None = None
    to_account_ref: str | None = None
    amount: Decimal = Field(gt=0)
    occurred_on: date | None = None
    note: str | None = Field(default=None, max_length=500)


class AddIou(_Action):
    type: Literal["add_iou"]
    person: str = Field(min_length=1, max_length=120)
    direction: Literal["they_owe", "i_owe"] = "they_owe"
    amount: Decimal = Field(gt=0)
    note: str | None = Field(default=None, max_length=500)


class AddRecurring(_Action):
    type: Literal["add_recurring"]
    kind: Literal["expense", "income"] = "expense"
    account: str | None = None
    account_ref: str | None = None
    amount: Decimal = Field(gt=0)
    category: str | None = None
    merchant: str | None = None
    note: str | None = None
    frequency: Literal["daily", "weekly", "monthly", "yearly"] = "monthly"
    interval: int = Field(default=1, ge=1, le=24)
    day_of_month: int | None = Field(default=None, ge=1, le=31)
    start_on: date | None = None
    # Recurring rules cannot split or remind yet. They are accepted so the plan is honest about it.
    split: SplitSpec | None = None
    reminder_days_before: int | None = Field(default=None, ge=0, le=30)

    @model_validator(mode="before")
    @classmethod
    def _flatten_schedule(cls, value: Any) -> Any:
        if not isinstance(value, dict):
            return value
        schedule = value.get("schedule")
        if isinstance(schedule, dict):
            value = {**schedule, **{k: v for k, v in value.items() if k != "schedule"}}
        reminder = value.get("reminder")
        if isinstance(reminder, dict) and "reminder_days_before" not in value:
            value = {**value, "reminder_days_before": reminder.get("days_before")}
        return value


class DateRange(BaseModel):
    model_config = ConfigDict(populate_by_name=True)
    from_: date | None = Field(default=None, alias="from")
    to: date | None = None


class QueryFilter(BaseModel):
    category: str | None = None
    merchant: str | None = None
    with_person: str | None = None
    date_range: DateRange | None = None


class QueryTransactions(_Action):
    type: Literal["query_transactions"]
    filter: QueryFilter = Field(default_factory=QueryFilter)
    aggregate: Literal["sum", "count", "list"] = "sum"


PlanAction = Annotated[
    Union[
        CreateAccount,
        CreateTrip,
        AddTransaction,
        AddTransfer,
        AddIou,
        AddRecurring,
        QueryTransactions,
    ],
    Field(discriminator="type"),
]

WRITE_TYPES = frozenset(
    {"create_account", "create_trip", "add_transaction", "add_transfer", "add_iou", "add_recurring"}
)


class ParsedPlan(BaseModel):
    """What the model returned once each action has passed validation."""

    actions: list[PlanAction] = Field(default_factory=list)
    deferred: list[str] = Field(default_factory=list)
    rejected: list[str] = Field(default_factory=list)  # actions the model sent that we threw away


# ---------------------------------------------------------------------------
# API shapes
# ---------------------------------------------------------------------------


class PlanRequest(BaseModel):
    text: str = Field(min_length=1, max_length=600)

    @field_validator("text")
    @classmethod
    def _clean(cls, value: str) -> str:
        cleaned = " ".join(value.strip().split())
        if not cleaned:
            raise ValueError("text is required")
        return cleaned


class PlanApplyRequest(BaseModel):
    actions: list[PlanAction] = Field(min_length=1, max_length=20)


class SplitLinePreview(BaseModel):
    name: str
    amount: Decimal
    is_you: bool = False
    is_new_friend: bool = False


class PlanStep(BaseModel):
    index: int
    type: str
    summary: str
    status: Literal["preview", "done", "failed", "skipped"] = "preview"
    warnings: list[str] = Field(default_factory=list)
    issues: list[str] = Field(default_factory=list)
    split: list[SplitLinePreview] = Field(default_factory=list)
    id: UUID | None = None
    result: dict[str, Any] | None = None


class QuotaPublic(BaseModel):
    enforced: bool
    limit: int
    used: int
    remaining: int
    window_hours: int
    next_available_at: datetime | None = None
    slot_free_at: list[datetime] = Field(default_factory=list)


class PlanResponse(BaseModel):
    kind: Literal["write", "query", "empty"]
    steps: list[PlanStep]
    actions: list[dict[str, Any]]  # the validated JSON, send it back to apply
    deferred: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    can_apply: bool = False
    quota: QuotaPublic
    model: str | None = None
    prompt_tokens: int = 0
    completion_tokens: int = 0


class PlanApplyResponse(BaseModel):
    steps: list[PlanStep]
    applied: int
    failed: bool = False


class SampleQuery(BaseModel):
    id: str
    level: Literal["simple", "nested", "question"]
    title: str
    text: str
    steps: list[str]
    note: str | None = None
    example_json: dict[str, Any]
