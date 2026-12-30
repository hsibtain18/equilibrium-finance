"""Reset or refresh data. Every route needs the `X-Admin-Key` header."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.api.deps_admin import require_admin_key
from app.db.session import get_db
from app.schemas.admin_data import (
    DataSummary,
    PurgeTestAccountsRequest,
    PurgeTestAccountsResult,
    ResetUserRequest,
    ResetUserResult,
    SetPlanRequest,
)
from app.services import data_reset
from app.services.auth import AuthError

router = APIRouter(prefix="/admin/data", tags=["admin-data"], dependencies=[Depends(require_admin_key)])


@router.get("/summary", response_model=DataSummary)
def get_summary(db: Session = Depends(get_db)) -> DataSummary:
    """Row counts, to see what is in the database before or after a reset."""
    return data_reset.summary(db)


@router.post("/reset-user", response_model=ResetUserResult)
def post_reset_user(payload: ResetUserRequest, db: Session = Depends(get_db)) -> ResetUserResult:
    """Wipe one user's data and return them to first login.

    `reload_sample` then loads the sample pack again (a refresh); `delete_account` removes the login too.
    """
    try:
        return data_reset.reset_user(
            db, payload.email, delete_account=payload.delete_account, reload_sample=payload.reload_sample
        )
    except AuthError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc


@router.post("/set-plan", response_model=SetPlanRequest)
def post_set_plan(payload: SetPlanRequest, db: Session = Depends(get_db)) -> SetPlanRequest:
    """Move an account to the free or USplit Plus plan. Plus can't be bought in the app yet."""
    try:
        data_reset.set_plan(db, payload.email, payload.plan)
    except AuthError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc
    return payload


@router.post("/purge-test-accounts", response_model=PurgeTestAccountsResult)
def post_purge_test_accounts(
    payload: PurgeTestAccountsRequest, db: Session = Depends(get_db)
) -> PurgeTestAccountsResult:
    """Delete throwaway accounts named `<prefix>*@example.com`.

    It only lists the matches unless `dry_run` is false, and addresses outside example.com never match.
    """
    return data_reset.purge_test_accounts(db, payload.prefix, dry_run=payload.dry_run)
