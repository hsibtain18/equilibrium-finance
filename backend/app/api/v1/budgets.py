from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, require_ledger_writable
from app.db.session import get_db
from app.models.user import User
from app.schemas.v1_extra import BudgetCreate, BudgetPublic
from app.services.auth import AuthError
from app.services.v1_features import create_budget, list_budgets

router = APIRouter(prefix="/budgets", tags=["budgets"])


@router.get("", response_model=list[BudgetPublic])
def get_budgets(
    year: int | None = Query(default=None),
    month: int | None = Query(default=None),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> list[BudgetPublic]:
    today = date.today()
    return list_budgets(db, current_user.id, year or today.year, month or today.month)


@router.post("", response_model=BudgetPublic, status_code=201)
def post_budget(
    payload: BudgetCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_ledger_writable),
) -> BudgetPublic:
    try:
        budget = create_budget(db, current_user.id, payload)
    except AuthError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc
    items = list_budgets(db, current_user.id, payload.year, payload.month)
    for item in items:
        if item.id == budget.id:
            return item
    return BudgetPublic.model_validate(budget)
