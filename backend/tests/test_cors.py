"""The installed app's WebView must be allowed to call the API."""

import pytest

from tests.helpers import client


@pytest.mark.parametrize("origin", ["https://localhost", "http://localhost", "capacitor://localhost"])
def test_app_origins_pass_cors_preflight(origin: str) -> None:
    res = client.options(
        "/api/v1/auth/login",
        headers={
            "Origin": origin,
            "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": "content-type,authorization",
        },
    )
    assert res.status_code == 200, res.text
    assert res.headers["access-control-allow-origin"] == origin


def test_unknown_origin_is_still_refused() -> None:
    res = client.options(
        "/api/v1/auth/login",
        headers={"Origin": "https://evil.example", "Access-Control-Request-Method": "POST"},
    )
    assert "access-control-allow-origin" not in res.headers
