from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.db.session import get_db
from app.models.user import User
from app.schemas.reports import MonthlyReport, RangeReport
from app.services import plan
from app.services.reports import monthly_report, range_report

router = APIRouter(prefix="/reports", tags=["reports"])


@router.get("/monthly", response_model=MonthlyReport)
def get_monthly_report(
    year: int | None = Query(default=None, ge=2000, le=2100),
    month: int | None = Query(default=None, ge=1, le=12),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> MonthlyReport:
    today = date.today()
    year, month = year or today.year, month or today.month
    plan.check_report(db, current_user.id, date(year, month, 1))
    return monthly_report(db, current_user.id, year, month, current_user.currency_code)


@router.get("/range", response_model=RangeReport)
def get_range_report(
    date_from: date,
    date_to: date,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> RangeReport:
    if date_from > date_to:
        raise HTTPException(status_code=422, detail="The start date is after the end date")
    if date_from.year < 2000 or date_to.year > 2100 or (date_to - date_from).days > 1830:
        raise HTTPException(status_code=422, detail="Choose a period of up to five years")
    plan.check_report(db, current_user.id, date_from)
    return range_report(db, current_user.id, date_from, date_to, current_user.currency_code)
