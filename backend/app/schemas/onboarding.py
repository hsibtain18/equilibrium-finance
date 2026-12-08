from __future__ import annotations

from pydantic import BaseModel, Field


class OnboardingStatus(BaseModel):
    tutorial_completed: bool
    sample_data_active: bool
    sample_country_code: str | None = None
    has_accounts: bool
    has_transactions: bool
    is_empty: bool
    show_sample_clear_prompt: bool


class PopulateSampleRequest(BaseModel):
    country_code: str = Field(default="PK", min_length=2, max_length=2)
