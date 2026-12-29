from datetime import date
from decimal import Decimal
from typing import Any
from uuid import UUID

from fastapi import APIRouter, Depends, File, HTTPException, Query, Response, UploadFile
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, require_ledger_writable
from app.db.session import get_db
from app.models.user import User
from app.schemas.assist import QuickDefaultsPublic
from app.schemas.ledger import ExpenseCreate, TransactionCreate, TransactionPublic
from app.schemas.person_ledger import SplitLinePublic
from app.schemas.v1_extra import ExpenseCreateV2, TransactionEditPublic, TransactionTotals, TransactionUpdate
from app.services.auth import AuthError
from app.services.gaps import get_transaction, save_receipt
from app.services.ledger import (
    create_expense,
    create_transaction,
    to_transaction_public,
)
from app.services.merchants import remember_category
from app.services.person_ledger import transaction_split_lines
from app.services.quick_add import quick_defaults
from app.services.expenses import (
    create_expense_v2,
    delete_transaction,
    list_edits,
    update_transaction,
)
from app.services.transaction_search import (
    export_transactions_csv,
    search_transactions,
    summarize_transactions,
)

router = APIRouter(prefix="/transactions", tags=["transactions"])


def transaction_filters(
    q: str | None = None,
    txn_type: str | None = None,
    account_id: UUID | None = None,
    category_id: UUID | None = None,
    tag: str | None = None,
    date_from: date | None = None,
    date_to: date | None = None,
    min_amount: Decimal | None = Query(default=None, ge=0),
    max_amount: Decimal | None = Query(default=None, ge=0),
) -> dict[str, Any]:
    return {
        "q": q,
        "txn_type": txn_type,
        "account_id": account_id,
        "category_id": category_id,
        "tag": tag,
        "date_from": date_from,
        "date_to": date_to,
        "min_amount": min_amount,
        "max_amount": max_amount,
    }


@router.get("", response_model=list[TransactionPublic])
def get_transactions(
    filters: dict[str, Any] = Depends(transaction_filters),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> list[TransactionPublic]:
    return search_transactions(db, current_user.id, limit=limit, offset=offset, **filters)


@router.get("/totals", response_model=TransactionTotals)
def get_transaction_totals(
    filters: dict[str, Any] = Depends(transaction_filters),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> TransactionTotals:
    return summarize_transactions(db, current_user.id, **filters)


@router.get("/export.csv")
def get_export_csv(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> Response:
    content = export_transactions_csv(db, current_user.id)
    return Response(
        content=content,
        media_type="text/csv",
        headers={"Content-Disposition": "attachment; filename=transactions.csv"},
    )


@router.post("/expenses", response_model=TransactionPublic, status_code=201)
def post_expense(
    payload: ExpenseCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_ledger_writable),
) -> TransactionPublic:
    try:
        txn = create_expense(db, current_user.id, payload)
    except AuthError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc
    remember_category(db, current_user.id, txn.merchant, txn.category_id)
    return to_transaction_public(db, txn)


@router.post("/expenses/rich", response_model=TransactionPublic, status_code=201)
def post_expense_rich(
    payload: ExpenseCreateV2,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_ledger_writable),
) -> TransactionPublic:
    try:
        txn = create_expense_v2(db, current_user.id, payload)
    except AuthError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc
    remember_category(db, current_user.id, txn.merchant, txn.category_id)
    return to_transaction_public(db, txn)


@router.post("", response_model=TransactionPublic, status_code=201)
def post_transaction(
    payload: TransactionCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_ledger_writable),
) -> TransactionPublic:
    try:
        txn = create_transaction(db, current_user.id, payload)
    except AuthError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc
    return to_transaction_public(db, txn)


@router.get("/quick-defaults", response_model=QuickDefaultsPublic)
def get_quick_defaults(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> QuickDefaultsPublic:
    return quick_defaults(db, current_user.id)


@router.get("/{txn_id}", response_model=TransactionPublic)
def get_one_transaction(
    txn_id: UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> TransactionPublic:
    try:
        return get_transaction(db, current_user.id, txn_id)
    except AuthError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc


@router.patch("/{txn_id}", response_model=TransactionPublic)
def patch_transaction(
    txn_id: UUID,
    payload: TransactionUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_ledger_writable),
) -> TransactionPublic:
    try:
        txn = update_transaction(db, current_user.id, txn_id, payload)
    except AuthError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc
    return to_transaction_public(db, txn)


@router.delete("/{txn_id}", status_code=204)
def remove_transaction(
    txn_id: UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_ledger_writable),
) -> Response:
    try:
        delete_transaction(db, current_user.id, txn_id)
    except AuthError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc
    return Response(status_code=204)


@router.post("/{txn_id}/receipt", response_model=TransactionPublic)
async def upload_receipt(
    txn_id: UUID,
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_ledger_writable),
) -> TransactionPublic:
    data = await file.read()
    try:
        return save_receipt(db, current_user.id, txn_id, file.filename or "receipt.bin", data)
    except AuthError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc


@router.get("/{txn_id}/edits", response_model=list[TransactionEditPublic])
def get_edits(
    txn_id: UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> list[TransactionEditPublic]:
    try:
        return list_edits(db, current_user.id, txn_id)
    except AuthError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc


@router.get("/{txn_id}/splits", response_model=list[SplitLinePublic])
def get_splits(
    txn_id: UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> list[SplitLinePublic]:
    try:
        return transaction_split_lines(db, current_user, txn_id)
    except AuthError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc
