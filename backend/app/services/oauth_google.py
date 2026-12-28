"""Google authorization-code redirect. The client id and secret never leave the server."""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import secrets
import threading
import time
from dataclasses import dataclass
from urllib.parse import urlencode

import httpx
from fastapi import Request

from app.core.config import settings
from app.schemas.auth import TokenResponse
from app.services.auth import AuthError

STATE_COOKIE = "eq_oauth_state"
STATE_TTL_SECONDS = 600
HANDOFF_TTL_SECONDS = 120
_GOOGLE_AUTH = "https://accounts.google.com/o/oauth2/v2/auth"
_GOOGLE_TOKEN = "https://oauth2.googleapis.com/token"

_lock = threading.Lock()
_handoffs: dict[str, tuple[float, TokenResponse]] = {}


def public_api_base(request: Request) -> str:
    configured = settings.api_public_url.strip().rstrip("/")
    if configured:
        return configured
    if settings.trust_proxy_headers:
        proto = (request.headers.get("x-forwarded-proto") or request.url.scheme).split(",")[0].strip()
        host = (request.headers.get("x-forwarded-host") or request.headers.get("host") or "").split(",")[0].strip()
        if host:
            return f"{proto}://{host}"
    return str(request.base_url).rstrip("/")


def google_redirect_uri(request: Request) -> str:
    return f"{public_api_base(request)}{settings.api_prefix}/auth/social/google/callback"


def sign_state(*, country_code: str) -> str:
    payload = {
        "p": "google",
        "c": country_code,
        "n": secrets.token_urlsafe(16),
        "exp": int(time.time()) + STATE_TTL_SECONDS,
    }
    body = base64.urlsafe_b64encode(json.dumps(payload, separators=(",", ":")).encode()).decode().rstrip("=")
    sig = hmac.new(settings.secret_key.encode(), body.encode(), hashlib.sha256).hexdigest()
    return f"{body}.{sig}"


def read_state(token: str) -> dict:
    try:
        body, sig = token.split(".", 1)
    except ValueError as exc:
        raise AuthError("Invalid OAuth state", status_code=400) from exc
    expected = hmac.new(settings.secret_key.encode(), body.encode(), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(expected, sig):
        raise AuthError("Invalid OAuth state", status_code=400)
    pad = "=" * (-len(body) % 4)
    try:
        data = json.loads(base64.urlsafe_b64decode(body + pad))
    except (json.JSONDecodeError, ValueError) as exc:
        raise AuthError("Invalid OAuth state", status_code=400) from exc
    if int(data.get("exp", 0)) < time.time():
        raise AuthError("OAuth state expired", status_code=400)
    if data.get("p") != "google" or not data.get("c"):
        raise AuthError("Invalid OAuth state", status_code=400)
    return data


def authorize_url(*, client_id: str, redirect_uri: str, state: str) -> str:
    query = urlencode(
        {
            "client_id": client_id,
            "redirect_uri": redirect_uri,
            "response_type": "code",
            "scope": "openid email profile",
            "state": state,
            "prompt": "select_account",
        }
    )
    return f"{_GOOGLE_AUTH}?{query}"


@dataclass(frozen=True)
class GoogleCode:
    id_token: str
    access_token: str | None = None


def exchange_google_code(*, code: str, client_id: str, client_secret: str, redirect_uri: str) -> GoogleCode:
    try:
        resp = httpx.post(
            _GOOGLE_TOKEN,
            data={
                "code": code,
                "client_id": client_id,
                "client_secret": client_secret,
                "redirect_uri": redirect_uri,
                "grant_type": "authorization_code",
            },
            timeout=15,
        )
    except httpx.HTTPError as exc:
        raise AuthError("Google sign-in could not be completed", status_code=502) from exc
    if resp.status_code != 200:
        raise AuthError("Google sign-in could not be completed", status_code=401)
    body = resp.json()
    id_token = body.get("id_token")
    access_token = body.get("access_token")
    if not isinstance(id_token, str) or not id_token:
        raise AuthError("Google did not return an ID token", status_code=401)
    return GoogleCode(
        id_token=id_token,
        access_token=access_token if isinstance(access_token, str) and access_token else None,
    )


def google_userinfo(access_token: str) -> dict:
    """Profile from Google. The ID token often leaves the photo out."""
    try:
        resp = httpx.get(
            "https://openidconnect.googleapis.com/v1/userinfo",
            headers={"Authorization": f"Bearer {access_token}"},
            timeout=15,
        )
    except httpx.HTTPError:
        return {}
    if resp.status_code != 200:
        return {}
    data = resp.json()
    return data if isinstance(data, dict) else {}


def issue_handoff(tokens: TokenResponse) -> str:
    code = secrets.token_urlsafe(32)
    with _lock:
        _purge_locked()
        _handoffs[code] = (time.time() + HANDOFF_TTL_SECONDS, tokens)
    return code


def take_handoff(code: str) -> TokenResponse:
    with _lock:
        _purge_locked()
        item = _handoffs.pop(code, None)
    if item is None:
        raise AuthError("Sign-in link is invalid or already used", status_code=401)
    return item[1]


def _purge_locked() -> None:
    now = time.time()
    expired = [key for key, (exp, _) in _handoffs.items() if exp < now]
    for key in expired:
        _handoffs.pop(key, None)
