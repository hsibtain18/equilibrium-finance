"""Emails carry the app's name, USplit, not the old one."""

from pathlib import Path

from app.core.config import Settings
from app.services import mailer

APP = Path(__file__).resolve().parents[1] / "app"


def test_rendered_email_is_signed_usplit():
    text, page = mailer.render_email("Heading", ["Line"], cta_label="Open", cta_url="https://example.com/x")
    assert "USplit" in text and "USplit" in page
    assert "equili" + "brium" not in (text + page).lower()


def test_plain_email_has_no_heading_or_button_styling():
    _text, page = mailer.render_email("Heading", ["Line"], cta_label="Open", cta_url="https://example.com/x", plain=True)
    assert "<h2" not in page and "style=" not in page
    assert '<a href="https://example.com/x">Open</a>' in page


def test_default_sender_is_usplit():
    assert Settings.model_fields["smtp_from"].default.startswith("USplit <")


def test_no_app_code_uses_the_old_name():
    old = "equili" + "brium"
    hits = [str(p.relative_to(APP)) for p in APP.rglob("*.py") if old in p.read_text(encoding="utf-8").lower()]
    assert hits == []
