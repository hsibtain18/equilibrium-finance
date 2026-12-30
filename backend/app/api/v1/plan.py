from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.core.config import settings
from app.db.session import get_db
from app.models.user import User
from app.schemas.plan import PlanCounts, PlanPublic, PlanUsed
from app.services import plan

router = APIRouter(prefix="/plan", tags=["plan"])


@router.get("", response_model=PlanPublic)
def get_plan(db: Session = Depends(get_db), current_user: User = Depends(get_current_user)) -> PlanPublic:
    free = PlanCounts(**plan.FREE_LIMITS, report_months=plan.FREE_REPORT_MONTHS)
    limits = free if plan.limits_apply(db, current_user.id) else PlanCounts()
    return PlanPublic(
        enabled=plan.enabled(db),
        plan=plan.plan_of(db, current_user.id),
        limits=limits,
        free=free,
        used=PlanUsed(**{kind: plan.used(db, current_user.id, kind) for kind in plan.FREE_LIMITS}),
        ai_free=settings.ai_quota_limit,
        ai_plus=settings.ai_quota_limit_plus,
    )
