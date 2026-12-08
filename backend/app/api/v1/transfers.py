from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, require_ledger_writable
from app.db.session import get_db
from app.models.user import User
from app.schemas.ledger import TransactionPublic
from app.schemas.v1_extra import TransferCreate
from app.services.auth import AuthError
from app.services.ledger import to_transaction_public
from app.services.v1_features import create_transfer

router = APIRouter(prefix="/transfers", tags=["transfers"])


@router.post("", response_model=TransactionPublic, status_code=201)
def post_transfer(
    payload: TransferCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_ledger_writable),
) -> TransactionPublic:
    try:
        txn = create_transfer(db, current_user.id, payload)
    except AuthError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc
    return to_transaction_public(db, txn)
