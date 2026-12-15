"""OAuth redirect helpers that do not need a database."""

from __future__ import annotations

import pytest

from app.schemas.auth import TokenResponse
from app.services.auth import AuthError
from app.services.oauth_google import authorize_url, issue_handoff, read_state, sign_state, take_handoff


def test_state_round_trip() -> None:
    token = sign_state(country_code="AE")
    assert read_state(token)["c"] == "AE"


def test_state_rejects_tampering() -> None:
    token = sign_state(country_code="PK")
    with pytest.raises(AuthError):
        read_state(token[:-4] + "abcd")


def test_handoff_is_single_use() -> None:
    tokens = TokenResponse(access_token="a" * 20, refresh_token="b" * 20, token_type="bearer")
    code = issue_handoff(tokens)
    assert take_handoff(code).access_token == "a" * 20
    with pytest.raises(AuthError):
        take_handoff(code)


def test_authorize_url_has_client_id_and_no_secret() -> None:
    url = authorize_url(
        client_id="cid-12345678",
        redirect_uri="http://127.0.0.1:8000/api/v1/auth/social/google/callback",
        state="state-value",
    )
    assert url.startswith("https://accounts.google.com/o/oauth2/v2/auth?")
    assert "client_id=cid-12345678" in url
    assert "client_secret" not in url
    assert "redirect_uri=" in url
