from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, require_ledger_writable
from app.db.session import get_db
from app.models.user import User
from app.schemas.ledger import AccountCreate, AccountPublic
from app.services.auth import AuthError
from app.services.ledger import create_account, list_accounts

router = APIRouter(prefix="/accounts", tags=["accounts"])


@router.get("", response_model=list[AccountPublic])
def get_accounts(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> list[AccountPublic]:
    return [AccountPublic.model_validate(a) for a in list_accounts(db, current_user.id)]


@router.post("", response_model=AccountPublic, status_code=201)
def post_account(
    payload: AccountCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_ledger_writable),
) -> AccountPublic:
    try:
        account = create_account(db, current_user.id, payload)
    except AuthError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc
    return AccountPublic.model_validate(account)
