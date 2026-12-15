from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, require_ledger_writable
from app.core.config import settings
from app.db.session import get_db
from app.models.user import User
from app.schemas.ai_plan import (
    PlanApplyRequest,
    PlanApplyResponse,
    PlanRequest,
    PlanResponse,
    QuotaPublic,
    SampleQuery,
)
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
from app.services import ai_quota
from app.services.ai_parse import AiScopeError, check_llm_reachable, parse_expense_text
from app.services.ai_plan import apply_plan, build_response, run_plan_query
from app.services.ai_samples import samples_for_user
from app.schemas.ai_plan import ParsedPlan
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
    usage = None
    try:
        assert_ai_parse_allowed(current_user.id)
        usage = ai_quota.reserve(db, current_user.id, query_text=payload.text)
        result = parse_expense_text(db, current_user.id, payload.text)
        if result.source != "llm":
            ai_quota.refund(db, usage)  # the free offline parser answered, nothing paid was used
        return result
    except AiScopeError as exc:
        # Not about money: rejected, but the slot stays used because the model was asked.
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc
    except AuthError as exc:
        if usage is not None and exc.status_code != 429:
            ai_quota.refund(db, usage)
        headers = {"Retry-After": "3600"} if exc.status_code == 429 else None
        raise HTTPException(status_code=exc.status_code, detail=exc.message, headers=headers) from exc


@router.get("/quota", response_model=QuotaPublic)
def get_quota(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> QuotaPublic:
    status_ = ai_quota.quota_status(db, current_user.id)
    return QuotaPublic(
        enforced=status_.enforced,
        limit=status_.limit,
        used=status_.used,
        remaining=status_.remaining,
        window_hours=status_.window_hours,
        next_available_at=status_.next_available_at,
        slot_free_at=status_.slot_free_at,
    )


@router.get("/samples", response_model=list[SampleQuery])
def get_samples(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> list[SampleQuery]:
    return samples_for_user(db, current_user.id)


@router.post("/plan", response_model=PlanResponse)
def post_plan(
    payload: PlanRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> PlanResponse:
    """One text -> one JSON plan. Uses one of the user's AI queries and stores the text."""
    try:
        assert_ai_parse_allowed(current_user.id)
        return run_plan_query(db, current_user, payload.text)
    except AuthError as exc:
        headers = {"Retry-After": "3600"} if exc.status_code == 429 else None
        raise HTTPException(status_code=exc.status_code, detail=exc.message, headers=headers) from exc


@router.post("/plan/preview", response_model=PlanResponse)
def post_plan_preview(
    payload: PlanApplyRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> PlanResponse:
    """Re-check an edited plan (for example after choosing an account). Free: no model call."""
    try:
        return build_response(db, current_user, ParsedPlan(actions=payload.actions))
    except AuthError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc


@router.post("/plan/apply", response_model=PlanApplyResponse)
def post_plan_apply(
    payload: PlanApplyRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_ledger_writable),
) -> PlanApplyResponse:
    try:
        return apply_plan(db, current_user, payload.actions)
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
