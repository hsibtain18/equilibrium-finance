from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.db.session import get_db
from app.models.user import User
from app.schemas.onboarding import OnboardingStatus, PopulateSampleRequest
from app.services.auth import AuthError
from app.services.sample_data import (
    clear_sample_data,
    complete_tutorial,
    onboarding_status,
    populate_sample_data,
    reset_to_first_login,
)

router = APIRouter(prefix="/onboarding", tags=["onboarding"])


@router.get("/status", response_model=OnboardingStatus)
def get_onboarding_status(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> OnboardingStatus:
    return onboarding_status(db, current_user)


@router.post("/tutorial/complete", response_model=OnboardingStatus)
def post_tutorial_complete(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> OnboardingStatus:
    return complete_tutorial(db, current_user)


@router.post("/sample-data/populate", response_model=OnboardingStatus)
def post_populate_sample(
    payload: PopulateSampleRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> OnboardingStatus:
    try:
        return populate_sample_data(db, current_user, payload.country_code)
    except AuthError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc


@router.post("/sample-data/clear", response_model=OnboardingStatus)
def post_clear_sample(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> OnboardingStatus:
    return clear_sample_data(db, current_user)


@router.post("/reset-first-login", response_model=OnboardingStatus)
def post_reset_first_login(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> OnboardingStatus:
    """Clear this user's ledger and return empty first-login + tutorial state."""
    return reset_to_first_login(db, current_user)
