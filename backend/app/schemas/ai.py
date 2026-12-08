from __future__ import annotations

from datetime import date
from decimal import Decimal
from uuid import UUID

from pydantic import BaseModel, Field, field_validator


class ParseExpenseRequest(BaseModel):
    text: str = Field(min_length=1, max_length=500)

    @field_validator("text")
    @classmethod
    def _clean_text(cls, value: str) -> str:
        cleaned = " ".join(value.strip().split())
        if not cleaned:
            raise ValueError("text is required")
        return cleaned


class ExpenseDraft(BaseModel):
    txn_type: str = "expense"
    amount: Decimal | None = None
    occurred_on: date | None = None
    merchant: str | None = Field(default=None, max_length=160)
    note: str | None = Field(default=None, max_length=500)
    account_id: UUID | None = None
    account_hint: str | None = None
    category_id: UUID | None = None
    category_hint: str | None = None
    confidence: float = Field(default=0.0, ge=0.0, le=1.0)
    warnings: list[str] = Field(default_factory=list)

    @field_validator("txn_type")
    @classmethod
    def _validate_txn_type(cls, value: str) -> str:
        normalized = value.strip().lower()
        if normalized not in {"expense", "income"}:
            raise ValueError("txn_type must be expense or income")
        return normalized


class ParseExpenseResponse(BaseModel):
    draft: ExpenseDraft
    source: str  # llm | heuristic
    raw_text: str
    model: str | None = None


class AiStatusResponse(BaseModel):
    enabled: bool
    llm_reachable: bool
    model: str
    base_url: str
    fallback_heuristic: bool
