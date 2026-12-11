"""Schemas for logging helpers: quick-add defaults, merchant search and smart category match."""

from __future__ import annotations

from uuid import UUID

from pydantic import BaseModel


class QuickDefaultsPublic(BaseModel):
    account_id: UUID | None = None
    category_id: UUID | None = None
    recent_category_ids: list[UUID] = []
