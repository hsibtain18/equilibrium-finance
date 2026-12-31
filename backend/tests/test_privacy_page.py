"""The privacy policy is public and names everyone who receives people's data."""

from tests.helpers import client


def test_privacy_page_is_public_and_names_who_receives_data() -> None:
    res = client.get("/privacy")
    assert res.status_code == 200
    assert res.headers["content-type"].startswith("text/html")
    for who in ("Render", "Neon", "Brevo", "Google", "DeepSeek"):
        assert who in res.text
    assert 'href="/delete-account"' in res.text
