"""Add or change server configuration (Google keys and similar) without a redeploy.

Every route needs the `X-Admin-Key` header. Secret values are encrypted at rest and never returned.
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from sqlalchemy.orm import Session

from app.api.deps_admin import require_admin_key
from app.db.session import get_db
from app.schemas.app_config import (
    ConfigBulk,
    ConfigCreate,
    ConfigPatch,
    ConfigPublic,
    ConfigUpsert,
    GoogleConfigIn,
    GoogleConfigStatus,
    KnownConfigKey,
    PlanLimitsIn,
    PlanLimitsStatus,
)
from app.services import config_store, oauth_google, plan, social
from app.services.auth import AuthError

router = APIRouter(prefix="/admin/config", tags=["admin-config"], dependencies=[Depends(require_admin_key)])


def _fail(exc: AuthError) -> HTTPException:
    return HTTPException(status_code=exc.status_code, detail=exc.message)


@router.get("", response_model=list[ConfigPublic])
def list_settings(db: Session = Depends(get_db)) -> list[ConfigPublic]:
    """Every saved setting. Secret values are masked."""
    return config_store.list_config(db)


@router.get("/known-keys", response_model=list[KnownConfigKey])
def known_keys() -> list[KnownConfigKey]:
    """The keys the server reads today (Google sign-in)."""
    return config_store.KNOWN_KEYS


def _google_status(db: Session, request: Request) -> GoogleConfigStatus:
    sources = social.google_credential_sources(db)
    try:
        client_id, _ = social.google_oauth_credentials(db)
        configured = True
    except AuthError:
        client_id, configured = "", False
    return GoogleConfigStatus(
        configured=configured,
        client_id=client_id,
        client_id_source=sources["client_id"],
        client_secret_source=sources["client_secret"],
        redirect_uri=oauth_google.google_redirect_uri(request),
    )


@router.get("/google", response_model=GoogleConfigStatus)
def google_status(request: Request, db: Session = Depends(get_db)) -> GoogleConfigStatus:
    """Which Google client id and secret the server reads at runtime, and the redirect URI to allow in Google Cloud."""
    return _google_status(db, request)


@router.put("/google", response_model=GoogleConfigStatus)
def save_google(payload: GoogleConfigIn, request: Request, db: Session = Depends(get_db)) -> GoogleConfigStatus:
    """Save the Google client id and secret. The secret is stored encrypted. Sign-in uses them on the next request."""
    config_store.upsert_config(db, "google.client_id", payload.client_id.strip(), False, "Google OAuth web client id")
    config_store.upsert_config(
        db, "google.client_secret", payload.client_secret.strip(), True, "Google OAuth web client secret"
    )
    social.use_saved_google_credentials(db, payload.client_id.strip())
    return _google_status(db, request)


@router.delete("/google", status_code=status.HTTP_204_NO_CONTENT)
def clear_google(db: Session = Depends(get_db)) -> Response:
    """Remove the saved Google keys (the env vars, if any, apply again)."""
    for key in ("google.client_id", "google.client_secret"):
        try:
            config_store.delete_config(db, key)
        except AuthError:
            pass
    return Response(status_code=status.HTTP_204_NO_CONTENT)


def _limits_status(db: Session) -> PlanLimitsStatus:
    source = "default" if plan.saved_switch(db) is None else "saved"
    return PlanLimitsStatus(enabled=plan.enabled(db), source=source)


@router.get("/plan-limits", response_model=PlanLimitsStatus)
def plan_limits_status(db: Session = Depends(get_db)) -> PlanLimitsStatus:
    """Whether the free plan limits (trips, budgets, reports and so on) are switched on."""
    return _limits_status(db)


@router.put("/plan-limits", response_model=PlanLimitsStatus)
def save_plan_limits(payload: PlanLimitsIn, db: Session = Depends(get_db)) -> PlanLimitsStatus:
    """Switch the free plan limits on or off for everyone, from the next request. No redeploy needed.

    Send `enabled` true to switch on, false to switch off. Nothing saved is removed either way.
    The daily AI allowance is separate and stays on.
    """
    plan.set_enabled(db, payload.enabled)
    return _limits_status(db)


@router.post("", response_model=ConfigPublic, status_code=status.HTTP_201_CREATED)
def add_setting(payload: ConfigCreate, db: Session = Depends(get_db)) -> ConfigPublic:
    """Add a new setting. 409 if the key already exists."""
    try:
        return config_store.create_config(db, payload.key, payload.value, payload.is_secret, payload.description)
    except AuthError as exc:
        raise _fail(exc) from exc


@router.put("", response_model=list[ConfigPublic])
def upsert_many(payload: ConfigBulk, db: Session = Depends(get_db)) -> list[ConfigPublic]:
    """Add or replace up to 50 settings in one call, for example google.client_id and google.client_secret."""
    return [
        config_store.upsert_config(db, i.key, i.value, i.is_secret, i.description) for i in payload.items
    ]


@router.get("/{key}", response_model=ConfigPublic)
def get_setting(key: str, db: Session = Depends(get_db)) -> ConfigPublic:
    try:
        return config_store.get_public(db, key)
    except AuthError as exc:
        raise _fail(exc) from exc


@router.put("/{key}", response_model=ConfigPublic)
def put_setting(key: str, payload: ConfigUpsert, db: Session = Depends(get_db)) -> ConfigPublic:
    """Add the key, or replace its value if it exists."""
    if not _valid_key(key):
        raise HTTPException(status_code=422, detail="Key must be lowercase letters, digits, dot, dash or underscore")
    return config_store.upsert_config(db, key, payload.value, payload.is_secret, payload.description)


@router.patch("/{key}", response_model=ConfigPublic)
def patch_setting(key: str, payload: ConfigPatch, db: Session = Depends(get_db)) -> ConfigPublic:
    """Change only the fields you send."""
    try:
        return config_store.patch_config(db, key, payload.value, payload.is_secret, payload.description)
    except AuthError as exc:
        raise _fail(exc) from exc


@router.delete("/{key}", status_code=status.HTTP_204_NO_CONTENT)
def delete_setting(key: str, db: Session = Depends(get_db)) -> Response:
    try:
        config_store.delete_config(db, key)
    except AuthError as exc:
        raise _fail(exc) from exc
    return Response(status_code=status.HTTP_204_NO_CONTENT)


def _valid_key(key: str) -> bool:
    import re

    from app.schemas.app_config import KEY_PATTERN

    return bool(re.fullmatch(KEY_PATTERN, key))
