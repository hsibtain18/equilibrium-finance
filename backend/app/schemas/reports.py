from datetime import date
from decimal import Decimal
from uuid import UUID

from pydantic import BaseModel


class CategorySpend(BaseModel):
    category_id: UUID | None
    name: str
    amount: Decimal
    previous_amount: Decimal
    share_pct: float


class MonthlyReport(BaseModel):
    year: int
    month: int
    currency_code: str
    spent: Decimal
    income: Decimal
    net: Decimal
    previous_spent: Decimal
    change_pct: float | None
    categories: list[CategorySpend]


class MonthTotal(BaseModel):
    month: str  # YYYY-MM
    spent: Decimal
    income: Decimal


class RangeCategory(BaseModel):
    category_id: UUID | None
    name: str
    amount: Decimal
    share_pct: float


class RangeReport(BaseModel):
    date_from: date
    date_to: date
    currency_code: str
    spent: Decimal
    income: Decimal
    net: Decimal
    months: list[MonthTotal]
    categories: list[RangeCategory]
