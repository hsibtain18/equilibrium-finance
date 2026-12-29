from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app.api.deps import forget_cached_user, get_current_user
from app.core.config import settings
from app.db.session import get_db
from app.models.user import User
from app.schemas.auth import (
    CountryOption,
    ForgotPasswordRequest,
    ResetPasswordRequest,
    SetCountryRequest,
    LoginRequest,
    LogoutRequest,
    RefreshRequest,
    RegisterRequest,
    RegisterResponse,
    TokenResponse,
    UserPublic,
    VerifyEmailRequest,
)
from app.services.auth import (
    AuthError,
    authenticate_user,
    logout_session,
    register_user,
    rotate_refresh_token,
)
from app.services.email_verification import send_code, verify
from app.services.password_reset import request_code, reset_password
from app.services.profile import change_country, country_options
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
            country_code=payload.country_code,
        )
    except AuthError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc

    return RegisterResponse(user=UserPublic.model_validate(user), tokens=tokens)


@router.post("/welcome")
def welcome(current_user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> dict[str, bool]:
    """Send the welcome email once the person has chosen a country. Safe to call again."""
    from app.services.welcome import send_welcome

    send_welcome(db, current_user)
    return {"ok": True}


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
    request: Request,
    payload: LogoutRequest,
    db: Session = Depends(get_db),
    credentials: HTTPAuthorizationCredentials | None = Depends(optional_bearer),
) -> None:
    user_id = None
    if credentials is not None:
        try:
            user_id = get_current_user(request, credentials, db).id
        except HTTPException:
            user_id = None
    logout_session(db, refresh_token=payload.refresh_token, user_id=user_id)


@router.get("/me", response_model=UserPublic)
def me(current_user: User = Depends(get_current_user)) -> UserPublic:
    return UserPublic.model_validate(current_user)


@router.get("/countries", response_model=list[CountryOption])
def countries() -> list[dict[str, str]]:
    """Countries a profile can be created in (public: the sign-up form needs it)."""
    return country_options()


@router.put("/me/country", response_model=UserPublic)
def set_country(
    payload: SetCountryRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> UserPublic:
    """Change country while the ledger is still empty. After that the currency is fixed."""
    try:
        user = change_country(db, current_user, payload.country_code)
    except AuthError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc
    forget_cached_user(user.id)
    return UserPublic.model_validate(user)


@router.post("/email/code", status_code=204)
def post_email_code(current_user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> None:
    """Emails a new code to confirm the signed-in person's address."""
    try:
        send_code(db, current_user)
    except AuthError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc


@router.post("/email/verify", response_model=UserPublic)
def post_email_verify(
    payload: VerifyEmailRequest, current_user: User = Depends(get_current_user), db: Session = Depends(get_db)
) -> UserPublic:
    try:
        user = verify(db, current_user, payload.code)
    except AuthError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc
    forget_cached_user(user.id)
    return UserPublic.model_validate(user)


@router.post("/password/forgot", status_code=204)
def post_forgot_password(payload: ForgotPasswordRequest, request: Request, db: Session = Depends(get_db)) -> None:
    """Emails a code if the address has an account. Answers the same either way."""
    try:
        request_code(db, str(payload.email), _client_ip(request))
    except AuthError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc


@router.post("/password/reset", status_code=204)
def post_reset_password(payload: ResetPasswordRequest, db: Session = Depends(get_db)) -> None:
    try:
        user = reset_password(db, str(payload.email), payload.code, payload.new_password)
    except AuthError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc
    forget_cached_user(user.id)
