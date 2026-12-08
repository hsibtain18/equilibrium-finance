from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, require_ledger_writable
from app.db.session import get_db
from app.models.user import User
from app.schemas.ledger import CategoryCreate, CategoryPublic
from app.services.auth import AuthError
from app.services.ledger import create_category, list_categories

router = APIRouter(prefix="/categories", tags=["categories"])


@router.get("", response_model=list[CategoryPublic])
def get_categories(
    kind: str | None = Query(default=None),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> list[CategoryPublic]:
    return [
        CategoryPublic.model_validate(c)
        for c in list_categories(db, current_user.id, kind=kind)
    ]


@router.post("", response_model=CategoryPublic, status_code=201)
def post_category(
    payload: CategoryCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_ledger_writable),
) -> CategoryPublic:
    try:
        category = create_category(db, current_user.id, payload)
    except AuthError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc
    return CategoryPublic.model_validate(category)
