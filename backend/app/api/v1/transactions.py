from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.db.session import get_db
from app.models.user import User
from app.schemas.ledger import ExpenseCreate, TransactionCreate, TransactionPublic
from app.services.auth import AuthError
from app.services.ledger import (
    create_expense,
    create_transaction,
    list_recent_transactions,
    to_transaction_public,
)

router = APIRouter(prefix="/transactions", tags=["transactions"])


@router.get("", response_model=list[TransactionPublic])
def get_transactions(
    limit: int = Query(default=20, ge=1, le=100),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> list[TransactionPublic]:
    return list_recent_transactions(db, current_user.id, limit=limit)


@router.post("/expenses", response_model=TransactionPublic, status_code=201)
def post_expense(
    payload: ExpenseCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> TransactionPublic:
    try:
        txn = create_expense(db, current_user.id, payload)
    except AuthError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc
    return to_transaction_public(db, txn)


@router.post("", response_model=TransactionPublic, status_code=201)
def post_transaction(
    payload: TransactionCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> TransactionPublic:
    try:
        txn = create_transaction(db, current_user.id, payload)
    except AuthError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc
    return to_transaction_public(db, txn)
