from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.core.config import settings
from app.db.session import get_db
from app.models.user import User
from app.schemas.ai import (
    AiStatusResponse,
    AskRequest,
    AskResponse,
    LearnMerchantRequest,
    MerchantMemoryPublic,
    NudgePublic,
    ParseExpenseRequest,
    ParseExpenseResponse,
)
from app.services.ai_ask import answer_question
from app.services.ai_memory import delete_memory, learn_merchant, list_memories
from app.services.ai_nudges import build_nudges
from app.services.ai_parse import check_llm_reachable, parse_expense_text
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


@router.post("/parse", response_model=ParseExpenseResponse)
@router.post("/parse-expense", response_model=ParseExpenseResponse)
def post_parse_expense(
    payload: ParseExpenseRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> ParseExpenseResponse:
    try:
        assert_ai_parse_allowed(current_user.id)
        return parse_expense_text(db, current_user.id, payload.text)
    except AuthError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc


@router.post("/learn", response_model=MerchantMemoryPublic)
def post_learn_merchant(
    payload: LearnMerchantRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> MerchantMemoryPublic:
    try:
        return learn_merchant(db, current_user.id, payload)
    except AuthError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc


@router.get("/memory", response_model=list[MerchantMemoryPublic])
def get_merchant_memory(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> list[MerchantMemoryPublic]:
    return list_memories(db, current_user.id)


@router.delete("/memory/{memory_id}", status_code=status.HTTP_204_NO_CONTENT)
def remove_merchant_memory(
    memory_id: UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> Response:
    try:
        delete_memory(db, current_user.id, memory_id)
    except AuthError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/ask", response_model=AskResponse)
def post_ask(
    payload: AskRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> AskResponse:
    try:
        assert_ai_parse_allowed(current_user.id)
        return answer_question(db, current_user.id, payload.question)
    except AuthError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc


@router.get("/nudges", response_model=list[NudgePublic])
def get_nudges(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> list[NudgePublic]:
    return build_nudges(db, current_user.id)
