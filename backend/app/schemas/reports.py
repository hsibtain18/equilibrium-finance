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
