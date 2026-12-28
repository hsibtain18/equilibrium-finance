import hmac
import logging

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.responses import RedirectResponse
from sqlalchemy.orm import Session

from app.api.deps_admin import require_admin_key
from app.core.config import settings
from app.core.countries import normalize_country
from app.db.session import get_db
from app.schemas.auth import TokenResponse
from app.schemas.social import (
    SocialExchangeRequest,
    SocialLoginRequest,
    SocialProviderAdmin,
    SocialProviderPatch,
    SocialProviderPublic,
    SocialProviderUpsert,
)
from app.services.auth import AuthError
from app.services.oauth_google import (
    STATE_COOKIE,
    authorize_url,
    exchange_google_code,
    google_redirect_uri,
    issue_handoff,
    read_state,
    sign_state,
    take_handoff,
)
from app.services.social import (
    google_oauth_credentials,
    list_admin_providers,
    list_public_providers,
    login_with_google_id_token,
    patch_provider,
    social_login,
    upsert_provider,
)

router = APIRouter(tags=["social"])
log = logging.getLogger(__name__)

# Logins started from the Android app come back through this URL scheme (see the manifest intent-filter).
APP_SCHEME = "com.equilibrium.finance"
APP_COOKIE = "eq_oauth_app"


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


def _return_url(request: Request, path: str) -> str:
    """Web logins return to APP_BASE_URL. Logins started from the Android app return through its URL scheme."""
    path = path.lstrip("/")
    if request.cookies.get(APP_COOKIE) == "1":
        return f"{APP_SCHEME}://{path}"
    return f"{settings.app_base_url.rstrip('/')}/{path}"


def _redirect(request: Request, path: str) -> RedirectResponse:
    response = RedirectResponse(_return_url(request, path), status_code=302)
    response.delete_cookie(STATE_COOKIE, path="/")
    response.delete_cookie(APP_COOKIE, path="/")
    return response


def _set_state_cookie(response: Response, state: str, request: Request) -> None:
    response.set_cookie(
        STATE_COOKIE,
        state,
        max_age=600,
        httponly=True,
        secure=settings.is_production or request.url.scheme == "https",
        samesite="lax",
        path="/",
    )


@router.get("/auth/social/{provider_key}/start")
def start_social_redirect(
    provider_key: str,
    request: Request,
    country_code: str = "PK",
    client: str = "web",
    db: Session = Depends(get_db),
) -> RedirectResponse:
    """Send the browser to the provider. The frontend never sees the client id or secret."""
    if provider_key.strip().lower() != "google":
        raise HTTPException(status_code=501, detail="This provider is not implemented yet")
    try:
        country = normalize_country(country_code)
        client_id, _secret = google_oauth_credentials(db)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except AuthError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc

    state = sign_state(country_code=country)
    target = authorize_url(
        client_id=client_id,
        redirect_uri=google_redirect_uri(request),
        state=state,
    )
    response = RedirectResponse(target, status_code=302)
    _set_state_cookie(response, state, request)
    if client == "app":
        response.set_cookie(
            APP_COOKIE,
            "1",
            max_age=600,
            httponly=True,
            secure=settings.is_production or request.url.scheme == "https",
            samesite="lax",
            path="/",
        )
    else:
        response.delete_cookie(APP_COOKIE, path="/")
    return response


@router.get("/auth/social/google/callback")
def google_social_callback(
    request: Request,
    code: str | None = None,
    state: str | None = None,
    error: str | None = None,
    db: Session = Depends(get_db),
) -> RedirectResponse:
    """Google returns here. Exchange the code, then hand the browser a one-time app code."""
    if error:
        return _redirect(request, "auth/login?error=" + ("oauth_denied" if error == "access_denied" else "oauth_failed"))
    cookie = request.cookies.get(STATE_COOKIE)
    if not code or not state or not cookie or not hmac_equal(cookie, state):
        return _redirect(request, "auth/login?error=oauth_state")
    try:
        payload = read_state(state)
        client_id, secret = google_oauth_credentials(db)
        google = exchange_google_code(
            code=code,
            client_id=client_id,
            client_secret=secret,
            redirect_uri=google_redirect_uri(request),
        )
        _user, tokens, is_new = login_with_google_id_token(
            db,
            id_token=google.id_token,
            client_id=client_id,
            country_code=str(payload["c"]),
            access_token=google.access_token,
        )
        handoff = issue_handoff(tokens)
    except AuthError as exc:
        log.warning("google oauth failed: %s (status %s)", exc.message, exc.status_code)
        return _redirect(request, "auth/login?error=oauth_failed")

    fresh = "&new=1" if is_new else ""
    return _redirect(request, f"auth/social/callback?code={handoff}{fresh}")


def hmac_equal(left: str, right: str) -> bool:
    return hmac.compare_digest(left, right)


@router.post("/auth/social/exchange", response_model=TokenResponse)
def post_social_exchange(payload: SocialExchangeRequest) -> TokenResponse:
    """Trade the one-time redirect code for access and refresh tokens. Single use."""
    try:
        return take_handoff(payload.code)
    except AuthError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc


@router.post("/auth/social/login", response_model=TokenResponse)
def post_social_login(payload: SocialLoginRequest, db: Session = Depends(get_db)) -> TokenResponse:
    try:
        _user, tokens, _is_new = social_login(
            db, provider=payload.provider, id_token=payload.id_token, country_code=payload.country_code
        )
    except AuthError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc
    return tokens