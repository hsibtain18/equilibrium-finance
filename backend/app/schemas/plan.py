from __future__ import annotations

from pydantic import BaseModel


class PlanCounts(BaseModel):
    """None means no limit."""

    trips: int | None = None
    recurring: int | None = None
    budgets: int | None = None
    goals: int | None = None
    reminders: int | None = None
    report_months: int | None = None


class PlanUsed(BaseModel):
    trips: int
    recurring: int
    budgets: int
    goals: int
    reminders: int


class PlanPublic(BaseModel):
    enabled: bool  # limits switched on for everyone
    plan: str
    limits: PlanCounts  # what applies to this account
    free: PlanCounts  # the free plan, for comparing
    used: PlanUsed
    ai_free: int
    ai_plus: int
