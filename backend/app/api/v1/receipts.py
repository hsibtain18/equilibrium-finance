from pathlib import Path

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse

from app.services.gaps import UPLOAD_DIR

router = APIRouter(prefix="/receipts", tags=["receipts"])


@router.get("/{filename}")
def get_receipt(filename: str) -> FileResponse:
    safe = Path(filename).name
    path = UPLOAD_DIR / safe
    if not path.exists():
        raise HTTPException(status_code=404, detail="Receipt not found")
    return FileResponse(path)
