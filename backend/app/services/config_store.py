"""Settings stored in the database (see /admin/config).

Reading order for anything the app consumes: the specific row (for example a social provider),
then this store, then the environment variable.
"""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.crypto import CryptoError, decrypt_value, encrypt_value
from app.models.app_config import AppConfig
from app.schemas.app_config import MASK, ConfigPublic, KnownConfigKey
from app.services.auth import AuthError

_SECRET_HINTS = ("secret", "password", "passwd", "token", "api_key", "apikey", "private", "credential")

# Keys the server reads today. Other keys can be saved too, but nothing uses them until code does.
KNOWN_KEYS: list[KnownConfigKey] = [
    KnownConfigKey(
        key="google.client_id",
        secret=False,
        used_by="Google sign-in redirect",
        description="OAuth web client id. Used when no Google row exists in /auth/social-providers.",
    ),
    KnownConfigKey(
        key="google.client_secret",
        secret=True,
        used_by="Google sign-in redirect",
        description="OAuth web client secret. Stored encrypted and never returned.",
    ),
]


def looks_secret(key: str) -> bool:
    lowered = key.lower()
    return any(hint in lowered for hint in _SECRET_HINTS)


def _public(row: AppConfig) -> ConfigPublic:
    return ConfigPublic(
        key=row.key,
        value=MASK if row.is_secret and row.value else ("" if row.is_secret else row.value),
        is_secret=row.is_secret,
        has_value=bool(row.value),
        description=row.description,
        updated_at=row.updated_at,
    )


def _row(db: Session, key: str) -> AppConfig | None:
    return db.scalar(select(AppConfig).where(AppConfig.key == key))


def list_config(db: Session) -> list[ConfigPublic]:
    rows = db.scalars(select(AppConfig).order_by(AppConfig.key.asc())).all()
    return [_public(r) for r in rows]


def get_public(db: Session, key: str) -> ConfigPublic:
    row = _row(db, key)
    if row is None:
        raise AuthError("Config key not found", status_code=404)
    return _public(row)


def upsert_config(
    db: Session, key: str, value: str, is_secret: bool | None, description: str | None
) -> ConfigPublic:
    secret = looks_secret(key) if is_secret is None else is_secret
    stored = encrypt_value(value) if secret and value else value
    row = _row(db, key)
    if row is None:
        row = AppConfig(key=key, value=stored, is_secret=secret, description=description)
        db.add(row)
    else:
        row.value = stored
        row.is_secret = secret
        if description is not None:
            row.description = description
    db.commit()
    db.refresh(row)
    return _public(row)


def create_config(
    db: Session, key: str, value: str, is_secret: bool | None, description: str | None
) -> ConfigPublic:
    if _row(db, key) is not None:
        raise AuthError("Config key already exists. Use PUT or PATCH to change it.", status_code=409)
    return upsert_config(db, key, value, is_secret, description)


def patch_config(
    db: Session, key: str, value: str | None, is_secret: bool | None, description: str | None
) -> ConfigPublic:
    row = _row(db, key)
    if row is None:
        raise AuthError("Config key not found", status_code=404)
    try:
        current = decrypt_value(row.value) if row.value else ""
    except CryptoError as exc:
        if value is None:
            raise AuthError(str(exc), status_code=409) from exc
        current = ""
    plain = current if value is None else value
    secret = row.is_secret if is_secret is None else is_secret
    row.is_secret = secret
    row.value = encrypt_value(plain) if secret and plain else plain
    if description is not None:
        row.description = description
    db.commit()
    db.refresh(row)
    return _public(row)


def delete_config(db: Session, key: str) -> None:
    row = _row(db, key)
    if row is None:
        raise AuthError("Config key not found", status_code=404)
    db.delete(row)
    db.commit()


def get_config_value(db: Session, key: str, default: str | None = None) -> str | None:
    """The decrypted value, or `default` when missing, empty or unreadable."""
    row = _row(db, key)
    if row is None or not row.value:
        return default
    try:
        return decrypt_value(row.value)
    except CryptoError:
        return default
