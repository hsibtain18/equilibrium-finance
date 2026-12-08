from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.core.config import settings
from app.db.session import get_db
from app.models.user import User
from app.schemas.ai import AiStatusResponse, ParseExpenseRequest, ParseExpenseResponse
from app.services.ai_parse import AiParseError, AiScopeError, check_llm_reachable, parse_expense_text
from app.services.ai_rate_limit import assert_ai_parse_allowed
from app.services.auth import AuthError

router = APIRouter(prefix="/ai", tags=["ai"])


@router.get("/status", response_model=AiStatusResponse)
def get_ai_status(
    current_user: User = Depends(get_current_user),
) -> AiStatusResponse:
    del current_user
    return AiStatusResponse(
        enabled=settings.llm_enabled,
        llm_reachable=check_llm_reachable(),
        model=settings.llm_model,
        base_url=settings.llm_base_url,
        fallback_heuristic=settings.llm_fallback_heuristic,
    )


@router.post("/parse-expense", response_model=ParseExpenseResponse)
def post_parse_expense(
    payload: ParseExpenseRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> ParseExpenseResponse:
    try:
        assert_ai_parse_allowed(current_user.id)
        return parse_expense_text(db, current_user.id, payload.text)
    except (AiScopeError, AiParseError, AuthError) as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc
