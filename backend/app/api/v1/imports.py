import json
from uuid import UUID

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, require_ledger_writable
from app.db.session import get_db
from app.models.user import User
from app.schemas.statement_import import (
    StatementImportCreate,
    StatementImportPublic,
    StatementImportUndone,
    StatementPreview,
)
from app.services.auth import AuthError
from app.services.statement_files import MAX_BYTES
from app.services.statement_import import list_imports, read_statement, save_import, undo_import
from app.services.throttle import assert_allowed

router = APIRouter(prefix="/imports", tags=["imports"])


@router.post("/read", response_model=StatementPreview)
def read_file(
    file: UploadFile = File(...),
    account_id: UUID = Form(...),
    password: str | None = Form(default=None, max_length=200),
    columns: str | None = Form(default=None, max_length=500),
    day_first: bool | None = Form(default=None),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_ledger_writable),
) -> StatementPreview:
    """Read a bank or card statement (PDF, Excel, CSV). Saves nothing, and the file is not kept.

    423 means the file needs a password: send it again with `password`. `columns` is a JSON object such as
    {"date": 0, "description": 1, "amount": 2}, for files whose columns couldn't be recognised.
    """
    try:
        assert_allowed(
            "statement-read", str(current_user.id), limit=40, window_seconds=3600,
            message="Too many files in a short time. Try again in a while.",
        )
        chosen = json.loads(columns) if columns else None
        if chosen is not None and not isinstance(chosen, dict):
            raise ValueError
        return read_statement(
            db,
            current_user,
            account_id=account_id,
            data=file.file.read(MAX_BYTES + 1),
            file_name=file.filename or "",
            password=password or None,
            columns=chosen,
            day_first=day_first,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail="Those columns aren't valid.") from exc
    except AuthError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc


@router.post("", response_model=StatementImportPublic, status_code=201)
def create_import(
    payload: StatementImportCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_ledger_writable),
) -> StatementImportPublic:
    """Save the checked rows of a statement in one go: all of them or none."""
    try:
        return StatementImportPublic.model_validate(save_import(db, current_user, payload))
    except AuthError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc


@router.get("", response_model=list[StatementImportPublic])
def get_imports(
    db: Session = Depends(get_db), current_user: User = Depends(get_current_user)
) -> list[StatementImportPublic]:
    return [StatementImportPublic.model_validate(i) for i in list_imports(db, current_user.id)]


@router.delete("/{import_id}", response_model=StatementImportUndone)
def delete_import(
    import_id: UUID, db: Session = Depends(get_db), current_user: User = Depends(require_ledger_writable)
) -> StatementImportUndone:
    """Undo an import: remove its transactions and put the balances back."""
    try:
        return undo_import(db, current_user.id, import_id)
    except AuthError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc
