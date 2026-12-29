from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.countries import normalize_country

from app.models.social import SocialAccount, SocialProvider
from app.models.user import User
from app.schemas.auth import TokenResponse
from app.schemas.social import (
    SocialProviderAdmin,
    SocialProviderPatch,
    SocialProviderPublic,
    SocialProviderUpsert,
)
from app.services.auth import AuthError, issue_tokens, normalize_email, revoke_all_refresh_tokens
from app.services.config_store import get_config_value
from app.services.email_verification import mark_verified
from app.services.oauth_google import google_userinfo


def _admin_view(row: SocialProvider) -> SocialProviderAdmin:
    return SocialProviderAdmin(
        id=row.id,
        provider_key=row.provider_key,
        display_name=row.display_name,
        client_id=row.client_id,
        has_secret=bool(row.client_secret),
        icon=row.icon,
        enabled=row.enabled,
        sort_order=row.sort_order,
        created_at=row.created_at,
        updated_at=row.updated_at,
    )


def _google_fallback(db: Session) -> tuple[str, str]:
    """Google keys saved through /admin/config, then the environment."""
    client_id = (get_config_value(db, "google.client_id") or settings.google_client_id).strip()
    secret = (get_config_value(db, "google.client_secret") or settings.google_client_secret).strip()
    return client_id, secret


def google_credential_sources(db: Session) -> dict[str, str]:
    """Where each Google credential is read from at runtime: provider, config, env or none."""
    row = db.scalar(
        select(SocialProvider).where(
            SocialProvider.provider_key == "google", SocialProvider.enabled.is_(True)
        )
    )
    out: dict[str, str] = {}
    for name, from_row, config_key, env_value in (
        ("client_id", row.client_id if row else "", "google.client_id", settings.google_client_id),
        ("client_secret", row.client_secret if row else "", "google.client_secret", settings.google_client_secret),
    ):
        if (from_row or "").strip():
            out[name] = "provider"
        elif (get_config_value(db, config_key) or "").strip():
            out[name] = "config"
        elif (env_value or "").strip():
            out[name] = "env"
        else:
            out[name] = "none"
    return out


def use_saved_google_credentials(db: Session, client_id: str) -> None:
    """A Google provider row outranks /admin/config, so keys saved there must not be shadowed by old ones."""
    row = db.scalar(select(SocialProvider).where(SocialProvider.provider_key == "google"))
    if row is not None:
        row.client_id = client_id
        row.client_secret = None  # the encrypted copy in /admin/config is the one to use
        db.commit()


def list_public_providers(db: Session) -> list[SocialProviderPublic]:
    rows = db.scalars(
        select(SocialProvider)
        .where(SocialProvider.enabled.is_(True))
        .order_by(SocialProvider.sort_order.asc(), SocialProvider.display_name.asc())
    ).all()
    public = [
        SocialProviderPublic(
            provider_key=r.provider_key,
            display_name=r.display_name,
            icon=r.icon,
            sort_order=r.sort_order,
        )
        for r in rows
    ]
    # Env-only Google still shows a button. The client id stays on the server.
    fallback_id, fallback_secret = _google_fallback(db)
    if fallback_id and fallback_secret:
        if not any(p.provider_key == "google" for p in public):
            public.append(
                SocialProviderPublic(
                    provider_key="google",
                    display_name="Google",
                    icon="google",
                    sort_order=0,
                )
            )
            public.sort(key=lambda p: (p.sort_order, p.display_name))
    return public


def list_admin_providers(db: Session) -> list[SocialProviderAdmin]:
    rows = db.scalars(
        select(SocialProvider).order_by(SocialProvider.sort_order.asc(), SocialProvider.display_name.asc())
    ).all()
    return [_admin_view(r) for r in rows]


def upsert_provider(db: Session, payload: SocialProviderUpsert) -> SocialProviderAdmin:
    key = payload.provider_key.strip().lower()
    row = db.scalar(select(SocialProvider).where(SocialProvider.provider_key == key))
    if row is None:
        row = SocialProvider(
            provider_key=key,
            display_name=payload.display_name.strip(),
            client_id=payload.client_id.strip(),
            client_secret=payload.client_secret.strip() if payload.client_secret else None,
            icon=(payload.icon or key).strip(),
            enabled=payload.enabled,
            sort_order=payload.sort_order,
        )
        db.add(row)
    else:
        row.display_name = payload.display_name.strip()
        row.client_id = payload.client_id.strip()
        if payload.client_secret is not None:
            row.client_secret = payload.client_secret.strip() or None
        row.icon = (payload.icon or key).strip()
        row.enabled = payload.enabled
        row.sort_order = payload.sort_order
    db.commit()
    db.refresh(row)
    return _admin_view(row)


def patch_provider(db: Session, provider_key: str, payload: SocialProviderPatch) -> SocialProviderAdmin:
    key = provider_key.strip().lower()
    row = db.scalar(select(SocialProvider).where(SocialProvider.provider_key == key))
    if row is None:
        raise AuthError("Social provider not found", status_code=404)
    if payload.display_name is not None:
        row.display_name = payload.display_name.strip()
    if payload.client_id is not None:
        row.client_id = payload.client_id.strip()
    if payload.client_secret is not None:
        row.client_secret = payload.client_secret.strip() or None
    if payload.icon is not None:
        row.icon = payload.icon.strip()
    if payload.enabled is not None:
        row.enabled = payload.enabled
    if payload.sort_order is not None:
        row.sort_order = payload.sort_order
    db.commit()
    db.refresh(row)
    return _admin_view(row)


def get_enabled_provider(db: Session, provider_key: str) -> SocialProvider:
    key = provider_key.strip().lower()
    row = db.scalar(
        select(SocialProvider).where(
            SocialProvider.provider_key == key, SocialProvider.enabled.is_(True)
        )
    )
    if row is None:
        raise AuthError("Social provider is not enabled", status_code=404)
    return row


def _verify_google_id_token(id_token: str, client_id: str) -> dict:
    try:
        from google.auth.transport import requests as google_requests
        from google.oauth2 import id_token as google_id_token
    except ImportError as exc:  # pragma: no cover
        raise AuthError("Google auth library missing on server", status_code=500) from exc

    try:
        info = google_id_token.verify_oauth2_token(
            id_token,
            google_requests.Request(),
            audience=client_id,
        )
    except Exception as exc:  # noqa: BLE001
        raise AuthError("Invalid Google ID token", status_code=401) from exc

    if info.get("iss") not in {"accounts.google.com", "https://accounts.google.com"}:
        raise AuthError("Invalid Google token issuer", status_code=401)
    if not info.get("email"):
        raise AuthError("Google account email is required", status_code=400)
    if not info.get("email_verified", False):
        raise AuthError("Google email is not verified", status_code=400)
    if not info.get("sub"):
        raise AuthError("Google subject missing", status_code=400)
    return info


def google_oauth_credentials(db: Session) -> tuple[str, str]:
    """Client id and secret for the redirect flow. /admin/config then env fill in anything the provider row lacks."""
    row = db.scalar(
        select(SocialProvider).where(
            SocialProvider.provider_key == "google", SocialProvider.enabled.is_(True)
        )
    )
    fallback_id, fallback_secret = _google_fallback(db)
    client_id = ((row.client_id if row else "") or fallback_id).strip()
    secret = ((row.client_secret if row and row.client_secret else "") or fallback_secret).strip()
    if not client_id or not secret:
        raise AuthError("Google sign-in is not configured", status_code=404)
    return client_id, secret


def social_login(
    db: Session, *, provider: str, id_token: str, country_code: str = "PK"
) -> tuple[User, TokenResponse, bool]:
    key = provider.strip().lower()
    cfg = get_enabled_provider(db, key)

    if key == "google":
        claims = _verify_google_id_token(id_token, cfg.client_id)
    else:
        raise AuthError(f"Provider '{key}' login is not implemented yet", status_code=501)
    return social_login_from_claims(db, provider=key, claims=claims, country_code=country_code)


def login_with_google_id_token(
    db: Session,
    *,
    id_token: str,
    client_id: str,
    country_code: str = "PK",
    access_token: str | None = None,
) -> tuple[User, TokenResponse, bool]:
    claims = _verify_google_id_token(id_token, client_id)
    if access_token:
        info = google_userinfo(access_token)
        picture = info.get("picture")
        if isinstance(picture, str) and picture.startswith("https://"):
            claims["picture"] = picture
        name = (info.get("name") or "").strip()
        if name and not (claims.get("name") or "").strip():
            claims["name"] = name
    return social_login_from_claims(db, provider="google", claims=claims, country_code=country_code)


def social_login_from_claims(
    db: Session, *, provider: str, claims: dict, country_code: str = "PK"
) -> tuple[User, TokenResponse, bool]:
    key = provider.strip().lower()
    subject = str(claims["sub"])
    email = normalize_email(str(claims["email"]))
    full_name = (claims.get("name") or "").strip() or None
    picture = claims.get("picture")
    avatar = picture if isinstance(picture, str) and picture.startswith("https://") and len(picture) <= 2048 else None

    link = db.scalar(
        select(SocialAccount).where(
            SocialAccount.provider_key == key, SocialAccount.provider_subject == subject
        )
    )
    if link is not None:
        user = db.scalar(select(User).where(User.id == link.user_id))
        if user is None or not user.is_active:
            raise AuthError("Account is disabled", status_code=403)
        if avatar:
            user.avatar_url = avatar
        if full_name and not user.full_name:
            user.full_name = full_name
        return user, issue_tokens(db, user), False

    user = db.scalar(select(User).where(User.email == email))
    is_new_user = user is None
    if user is None:
        user = User(
            email=email,
            password_hash=None,
            full_name=full_name,
            avatar_url=avatar,
            country_code=normalize_country(country_code),
        )
        db.add(user)
        db.flush()
    else:
        if not user.is_active:
            raise AuthError("Account is disabled", status_code=403)
        existing_for_user = db.scalar(
            select(SocialAccount).where(
                SocialAccount.user_id == user.id, SocialAccount.provider_key == key
            )
        )
        if existing_for_user is not None:
            if existing_for_user.provider_subject != subject:
                raise AuthError(
                    "This email is already linked to a different social account",
                    status_code=409,
                )
        elif user.password_hash and not user.email_verified:
            # Whoever set this password never proved the address is theirs; Google just did.
            user.password_hash = None
            revoke_all_refresh_tokens(db, user.id)
            mark_verified(db, user)
        elif user.password_hash:
            # Never silently link Google to a password account — that lets an
            # unverified email squatter keep password access after the real owner
            # signs in with Google.
            raise AuthError(
                "An account with this email already exists. Sign in with email and password.",
                status_code=409,
            )
        if avatar:
            user.avatar_url = avatar
        if full_name and not user.full_name:
            user.full_name = full_name

    existing_for_user = db.scalar(
        select(SocialAccount).where(
            SocialAccount.user_id == user.id, SocialAccount.provider_key == key
        )
    )
    if existing_for_user is None:
        db.add(
            SocialAccount(
                user_id=user.id,
                provider_key=key,
                provider_subject=subject,
                email=email,
            )
        )
        db.flush()

    tokens = issue_tokens(db, user)
    db.refresh(user)
    if is_new_user:
        from app.services.friends import claim_requests_for_new_user

        claim_requests_for_new_user(db, user)
    return user, tokens, is_new_user
