"""Paid-AI budget: each person gets N queries in any rolling 24 hours.

Every query uses up one slot, including ones that turn out not to be about money, because the
model was still called. A slot comes back 24 hours after it was used, so a query run at 23:59
is available again at 23:59 the next day. The query text is stored with the time and token counts.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from uuid import UUID

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models.ai_usage import AiQueryUsage
from app.models.user import User
from app.services import plan
from app.services.auth import AuthError


class AiQuotaExceeded(AuthError):
    def __init__(self, message: str, next_available_at: datetime) -> None:
        super().__init__(message, status_code=429)
        self.next_available_at = next_available_at


@dataclass(frozen=True)
class QuotaStatus:
    enforced: bool
    limit: int
    used: int
    remaining: int
    window_hours: int
    next_available_at: datetime | None  # when the next slot frees, only set when none are left
    slot_free_at: list[datetime]  # when each used slot comes back, soonest first


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _window() -> timedelta:
    return timedelta(hours=settings.ai_quota_window_hours)


def _used_times(db: Session, user_id: UUID, now: datetime) -> list[datetime]:
    rows = db.scalars(
        select(AiQueryUsage.created_at)
        .where(AiQueryUsage.user_id == user_id, AiQueryUsage.created_at > now - _window())
        .order_by(AiQueryUsage.created_at.asc())
    ).all()
    return [r if r.tzinfo else r.replace(tzinfo=timezone.utc) for r in rows]


def _limit_for(db: Session, user_id: UUID) -> int:
    plus = plan.plan_of(db, user_id) == plan.PLUS
    return settings.ai_quota_limit_plus if plus else settings.ai_quota_limit


def _status_from(times: list[datetime], limit: int) -> QuotaStatus:
    enforced = settings.ai_quota_enforced
    free_at = [t + _window() for t in times]
    used = len(times)
    remaining = max(limit - used, 0) if enforced else limit
    next_at = free_at[used - limit] if enforced and used >= limit else None
    return QuotaStatus(
        enforced=enforced,
        limit=limit,
        used=used,
        remaining=remaining,
        window_hours=settings.ai_quota_window_hours,
        next_available_at=next_at,
        slot_free_at=free_at,
    )


def quota_status(db: Session, user_id: UUID, now: datetime | None = None) -> QuotaStatus:
    return _status_from(_used_times(db, user_id, now or _now()), _limit_for(db, user_id))


def humanize_wait(delta: timedelta) -> str:
    minutes = max(int(delta.total_seconds() // 60), 1)
    hours, mins = divmod(minutes, 60)
    if hours and mins:
        return f"{hours} h {mins} min"
    return f"{hours} h" if hours else f"{mins} min"


def reserve(
    db: Session, user_id: UUID, now: datetime | None = None, *, query_text: str | None = None
) -> AiQueryUsage | None:
    """Take one slot before the model is called. Returns None when quotas are not enforced."""
    if not settings.ai_quota_enforced:
        return None
    moment = now or _now()
    # Lock the user row so two taps at once cannot both take the last slot.
    db.execute(select(User.id).where(User.id == user_id).with_for_update())
    times = _used_times(db, user_id, moment)
    status = _status_from(times, _limit_for(db, user_id))
    if status.remaining <= 0 and status.next_available_at is not None:
        db.rollback()
        wait = humanize_wait(status.next_available_at - moment)
        raise AiQuotaExceeded(
            f"You have used all {status.limit} AI queries for now. The next one is available in {wait}.",
            status.next_available_at,
        )
    text = " ".join((query_text or "").split())[:2000] or None
    usage = AiQueryUsage(user_id=user_id, model=settings.llm_model, query_text=text, created_at=moment)
    db.add(usage)
    db.commit()
    db.refresh(usage)
    return usage


def record_tokens(db: Session, usage: AiQueryUsage | None, prompt_tokens: int, completion_tokens: int) -> None:
    if usage is None:
        return
    usage.prompt_tokens = (usage.prompt_tokens or 0) + prompt_tokens
    usage.completion_tokens = (usage.completion_tokens or 0) + completion_tokens
    db.commit()


def refund(db: Session, usage: AiQueryUsage | None) -> None:
    """Give the slot back. Only for failures that are not the user's doing (model down, bad reply)."""
    if usage is None:
        return
    db.rollback()
    db.execute(delete(AiQueryUsage).where(AiQueryUsage.id == usage.id))
    db.commit()


def used_in_window(db: Session, user_id: UUID, now: datetime | None = None) -> int:
    moment = now or _now()
    return int(
        db.scalar(
            select(func.count())
            .select_from(AiQueryUsage)
            .where(AiQueryUsage.user_id == user_id, AiQueryUsage.created_at > moment - _window())
        )
        or 0
    )
