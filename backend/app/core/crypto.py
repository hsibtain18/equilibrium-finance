"""Encrypt secret configuration values before they are stored."""

from __future__ import annotations

import base64
import hashlib

from cryptography.fernet import Fernet, InvalidToken

from app.core.config import get_settings

PREFIX = "enc:v1:"


class CryptoError(Exception):
    """A stored value cannot be decrypted with the current key."""


def _fernet() -> Fernet:
    cfg = get_settings()
    material = (cfg.config_encryption_key or cfg.secret_key).encode()
    key = base64.urlsafe_b64encode(hashlib.sha256(material).digest())
    return Fernet(key)


def encrypt_value(plain: str) -> str:
    return PREFIX + _fernet().encrypt(plain.encode()).decode()


def decrypt_value(stored: str) -> str:
    if not stored.startswith(PREFIX):
        return stored
    try:
        return _fernet().decrypt(stored[len(PREFIX) :].encode()).decode()
    except InvalidToken as exc:
        raise CryptoError("Stored secret cannot be decrypted with the current key") from exc
