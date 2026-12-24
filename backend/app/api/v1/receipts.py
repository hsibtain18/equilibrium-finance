from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.db.session import get_db
from app.models.user import User
from app.services.gaps import UPLOAD_DIR, can_view_receipt

router = APIRouter(prefix="/receipts", tags=["receipts"])


@router.get("/{filename}")
def get_receipt(
    filename: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> FileResponse:
    safe = Path(filename).name
    path = UPLOAD_DIR / safe
    # The same answer for "not yours" and "not there", so file names cannot be probed.
    if not can_view_receipt(db, current_user.id, safe) or not path.is_file():
        raise HTTPException(status_code=404, detail="Receipt not found")
    return FileResponse(path, headers={"Cache-Control": "private, no-store"})
