from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.db.session import get_db
from app.models.user import User
from app.schemas.ledger import HomeSummary
from app.services.ledger import home_summary

router = APIRouter(prefix="/home", tags=["home"])


@router.get("/summary", response_model=HomeSummary)
def get_home_summary(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> HomeSummary:
    return home_summary(db, current_user.id, current_user.currency_code)
