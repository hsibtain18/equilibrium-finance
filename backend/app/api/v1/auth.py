from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.core.config import settings
from app.db.session import get_db
from app.models.user import User
from app.schemas.auth import (
    LoginRequest,
    LogoutRequest,
    RefreshRequest,
    RegisterRequest,
    RegisterResponse,
    TokenResponse,
    UserPublic,
)
from app.services.auth import (
    AuthError,
    authenticate_user,
    register_user,
    revoke_all_refresh_tokens,
    revoke_refresh_token,
    rotate_refresh_token,
)
from app.services.rate_limit import (
    assert_login_allowed,
    record_login_failure,
    record_login_success,
)

router = APIRouter(prefix="/auth", tags=["auth"])
optional_bearer = HTTPBearer(auto_error=False)


def _client_ip(request: Request) -> str:
    """Prefer the direct TCP peer. Only trust X-Forwarded-For when configured."""
    if settings.trust_proxy_headers:
        forwarded = request.headers.get("x-forwarded-for")
        if forwarded:
            return forwarded.split(",")[0].strip()
    if request.client:
        return request.client.host
    return "unknown"


@router.post("/register", response_model=RegisterResponse, status_code=201)
def register(payload: RegisterRequest, db: Session = Depends(get_db)) -> RegisterResponse:
    try:
        user, tokens = register_user(
            db,
            email=str(payload.email),
            password=payload.password,
            full_name=payload.full_name,
        )
    except AuthError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc

    return RegisterResponse(user=UserPublic.model_validate(user), tokens=tokens)


@router.post("/login", response_model=TokenResponse)
def login(
    payload: LoginRequest,
    request: Request,
    db: Session = Depends(get_db),
) -> TokenResponse:
    ip = _client_ip(request)
    email = str(payload.email)
    try:
        assert_login_allowed(email, ip)
        _user, tokens = authenticate_user(
            db,
            email=email,
            password=payload.password,
        )
    except AuthError as exc:
        if exc.status_code == 401:
            record_login_failure(email, ip)
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc

    record_login_success(email, ip)
    return tokens


@router.post("/refresh", response_model=TokenResponse)
def refresh(payload: RefreshRequest, db: Session = Depends(get_db)) -> TokenResponse:
    try:
        return rotate_refresh_token(db, payload.refresh_token)
    except AuthError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc


@router.post("/logout", status_code=204)
def logout(
    payload: LogoutRequest,
    db: Session = Depends(get_db),
    credentials: HTTPAuthorizationCredentials | None = Depends(optional_bearer),
) -> None:
    if payload.refresh_token:
        revoke_refresh_token(db, payload.refresh_token)
    if credentials is not None:
        try:
            user = get_current_user(credentials, db)
        except HTTPException:
            return
        revoke_all_refresh_tokens(db, user.id)


@router.get("/me", response_model=UserPublic)
def me(current_user: User = Depends(get_current_user)) -> UserPublic:
    return UserPublic.model_validate(current_user)
