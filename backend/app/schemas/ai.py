from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from uuid import UUID

from pydantic import BaseModel, Field, field_validator


def _clean(value: str) -> str:
    cleaned = " ".join(value.strip().split())
    if not cleaned:
        raise ValueError("text is required")
    return cleaned


class ParseExpenseRequest(BaseModel):
    text: str = Field(min_length=1, max_length=500)

    @field_validator("text")
    @classmethod
    def _clean_text(cls, value: str) -> str:
        return _clean(value)


class PersonRef(BaseModel):
    person_id: UUID | None = None
    name: str = Field(min_length=1, max_length=120)


class AiDraft(BaseModel):
    kind: str = "expense"  # expense | income | transfer | iou
    amount: Decimal | None = None
    occurred_on: date | None = None
    merchant: str | None = Field(default=None, max_length=160)
    note: str | None = Field(default=None, max_length=500)
    account_id: UUID | None = None
    account_hint: str | None = None
    to_account_id: UUID | None = None
    to_account_hint: str | None = None
    category_id: UUID | None = None
    category_hint: str | None = None
    split_with: list[PersonRef] = Field(default_factory=list)
    split_mode: str | None = None
    person: PersonRef | None = None
    iou_direction: str | None = None  # they_owe | i_owe
    memory_applied: bool = False
    confidence: float = Field(default=0.0, ge=0.0, le=1.0)
    warnings: list[str] = Field(default_factory=list)
    source_text: str | None = None

    @field_validator("kind")
    @classmethod
    def _validate_kind(cls, value: str) -> str:
        normalized = value.strip().lower()
        if normalized not in {"expense", "income", "transfer", "iou"}:
            raise ValueError("kind must be expense, income, transfer, or iou")
        return normalized


class ParseExpenseResponse(BaseModel):
    drafts: list[AiDraft]
    source: str  # llm | heuristic
    raw_text: str
    model: str | None = None


class AiStatusResponse(BaseModel):
    enabled: bool
    llm_reachable: bool
    model: str
    base_url: str
    fallback_heuristic: bool


class LearnMerchantRequest(BaseModel):
    merchant: str = Field(min_length=1, max_length=160)
    category_id: UUID | None = None
    account_id: UUID | None = None

    @field_validator("merchant")
    @classmethod
    def _clean_merchant(cls, value: str) -> str:
        return _clean(value)


class MerchantMemoryPublic(BaseModel):
    id: UUID
    merchant_display: str
    category_id: UUID | None
    category_name: str | None = None
    account_id: UUID | None
    account_name: str | None = None
    use_count: int
    updated_at: datetime


class AskRequest(BaseModel):
    question: str = Field(min_length=3, max_length=300)

    @field_validator("question")
    @classmethod
    def _clean_question(cls, value: str) -> str:
        return _clean(value)


class AskRow(BaseModel):
    label: str
    amount: Decimal
    detail: str | None = None


class AskResponse(BaseModel):
    intent: str
    answer: str
    period_label: str | None = None
    date_from: date | None = None
    date_to: date | None = None
    total: Decimal | None = None
    rows: list[AskRow] = Field(default_factory=list)
    source: str = "rules"  # rules | llm


class NudgePublic(BaseModel):
    id: str
    kind: str
    severity: str  # info | warn | critical
    title: str
    body: str
    action_url: str | None = None
