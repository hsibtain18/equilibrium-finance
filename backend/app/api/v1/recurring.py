from datetime import date
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, require_ledger_writable
from app.db.session import get_db
from app.models.user import User
from app.schemas.recurring import (
    RecurringCreate,
    RecurringPublic,
    RecurringRunResult,
    RecurringUpdate,
)
from app.services.auth import AuthError
from app.services import recurring as recurring_service

router = APIRouter(prefix="/recurring", tags=["recurring"])


@router.get("", response_model=list[RecurringPublic])
def get_recurring(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> list[RecurringPublic]:
    return recurring_service.list_recurring(db, current_user.id)


@router.post("", response_model=RecurringPublic, status_code=201)
def post_recurring(
    payload: RecurringCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_ledger_writable),
) -> RecurringPublic:
    try:
        return recurring_service.create_recurring(db, current_user, payload)
    except AuthError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc


@router.post("/run-due", response_model=RecurringRunResult)
def post_run_due(
    as_of: date | None = Query(default=None),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_ledger_writable),
) -> RecurringRunResult:
    try:
        return recurring_service.run_due_recurring(db, current_user, as_of=as_of)
    except AuthError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc


@router.patch("/{rule_id}", response_model=RecurringPublic)
def patch_recurring(
    rule_id: UUID,
    payload: RecurringUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_ledger_writable),
) -> RecurringPublic:
    try:
        return recurring_service.update_recurring(db, current_user, rule_id, payload)
    except AuthError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc


@router.delete("/{rule_id}", status_code=204)
def delete_recurring(
    rule_id: UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_ledger_writable),
) -> None:
    try:
        recurring_service.delete_recurring(db, current_user, rule_id)
    except AuthError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc
