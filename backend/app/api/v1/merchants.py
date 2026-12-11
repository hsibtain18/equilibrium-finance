from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.db.session import get_db
from app.models.user import User
from app.schemas.assist import MerchantSuggestion
from app.services.merchants import search_merchants

router = APIRouter(prefix="/merchants", tags=["merchants"])


@router.get("/search", response_model=list[MerchantSuggestion])
def get_merchant_search(
    q: str = Query(min_length=1, max_length=80),
    limit: int = Query(default=8, ge=1, le=20),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> list[MerchantSuggestion]:
    return search_merchants(db, current_user.id, q, limit)
