from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.api.deps_admin import require_admin_key
from app.db.session import get_db
from app.schemas.auth import TokenResponse
from app.schemas.social import (
    SocialLoginRequest,
    SocialProviderAdmin,
    SocialProviderPatch,
    SocialProviderPublic,
    SocialProviderUpsert,
)
from app.services.auth import AuthError
from app.services.social import (
    list_admin_providers,
    list_public_providers,
    patch_provider,
    social_login,
    upsert_provider,
)

router = APIRouter(tags=["social"])


@router.get("/auth/social-providers", response_model=list[SocialProviderPublic])
def get_public_social_providers(db: Session = Depends(get_db)) -> list[SocialProviderPublic]:
    """Enabled providers for login/register buttons (no secrets)."""
    return list_public_providers(db)


@router.get(
    "/auth/social-providers/manage",
    response_model=list[SocialProviderAdmin],
    dependencies=[Depends(require_admin_key)],
)
def get_admin_social_providers(db: Session = Depends(get_db)) -> list[SocialProviderAdmin]:
    return list_admin_providers(db)


@router.post(
    "/auth/social-providers",
    response_model=SocialProviderAdmin,
    status_code=201,
    dependencies=[Depends(require_admin_key)],
)
def put_social_provider(
    payload: SocialProviderUpsert,
    db: Session = Depends(get_db),
) -> SocialProviderAdmin:
    """Add or replace a social provider. Enabled providers appear as app buttons."""
    return upsert_provider(db, payload)


@router.patch(
    "/auth/social-providers/{provider_key}",
    response_model=SocialProviderAdmin,
    dependencies=[Depends(require_admin_key)],
)
def update_social_provider(
    provider_key: str,
    payload: SocialProviderPatch,
    db: Session = Depends(get_db),
) -> SocialProviderAdmin:
    try:
        return patch_provider(db, provider_key, payload)
    except AuthError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc


@router.post("/auth/social/login", response_model=TokenResponse)
def post_social_login(payload: SocialLoginRequest, db: Session = Depends(get_db)) -> TokenResponse:
    try:
        _user, tokens = social_login(
            db, provider=payload.provider, id_token=payload.id_token, country_code=payload.country_code
        )
    except AuthError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc
    return tokens
