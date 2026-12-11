"""Schemas for logging helpers: quick-add defaults, merchant search and smart category match."""

from __future__ import annotations

from typing import Literal
from uuid import UUID

from pydantic import BaseModel


class QuickDefaultsPublic(BaseModel):
    account_id: UUID | None = None
    category_id: UUID | None = None
    recent_category_ids: list[UUID] = []


class CategoryMatch(BaseModel):
    category_id: UUID | None = None
    category_name: str | None = None
    reason: Literal["memory", "history", "directory"] | None = None
    confidence: Literal["high", "medium"] | None = None
    detail: str | None = None


class MerchantSuggestion(BaseModel):
    name: str
    verified: bool
    source: Literal["history", "directory", "popular"]
    category_hint: str | None = None
    use_count: int = 0
