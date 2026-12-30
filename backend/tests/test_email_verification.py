"""A password sign-up proves it owns its address with an emailed code."""

import re
from uuid import uuid4

import pytest

from app.db.session import SessionLocal
from app.services import mailer, throttle
from app.services.social import social_login_from_claims
from tests.helpers import client, register_and_login

FRIENDS = "/api/v1/friends"
VERIFY = "/api/v1/auth/email/verify"


@pytest.fixture
def mail(monkeypatch):
    sent: list[mailer.Outgoing] = []
    monkeypatch.setattr(mailer, "mail_configured", lambda: True)
    monkeypatch.setattr(mailer, "send_email_background", sent.append)
    monkeypatch.setattr(mailer, "send_email", lambda m: sent.append(m) or mailer.SENT)
    throttle.reset_for_tests()
    return sent


def _code(sent: list, email: str) -> str:
    mine = [m for m in sent if email in str(m) and "Your code is" in m.text]
    return re.search(r"Your code is (\d{6})", mine[-1].text).group(1)


def _me(user: dict) -> dict:
    return client.get("/api/v1/auth/me", headers=user["headers"]).json()


def _confirm(sent: list, user: dict) -> None:
    res = client.post(VERIFY, headers=user["headers"], json={"code": _code(sent, user["email"])})
    assert res.status_code == 200, res.text
    assert res.json()["email_verified"] is True


def _ask(user: dict, email: str):
    return client.post(f"{FRIENDS}/requests", headers=user["headers"], json={"email": email})


def test_code_confirms_the_address_then_welcomes(mail):
    user = register_and_login()
    assert _me(user)["email_verified"] is False
    assert not any("account" in m.subject for m in mail)
    _confirm(mail, user)
    assert _me(user)["email_verified"] is True
    assert mail[-1].subject == "Your USplit account"


def test_the_account_stays_shut_until_the_code_is_entered(mail):
    user = register_and_login()
    closed = client.get("/api/v1/accounts", headers=user["headers"])
    assert closed.status_code == 403
    assert closed.json()["detail"] == "Enter the code we emailed you to finish signing up."
    assert client.get("/api/v1/onboarding/status", headers=user["headers"]).status_code == 403
    login = client.post("/api/v1/auth/login", json={"email": user["email"], "password": user["password"]})
    assert login.status_code == 200
    assert client.get("/api/v1/auth/me", headers=user["headers"]).status_code == 200
    _confirm(mail, user)
    assert client.get("/api/v1/accounts", headers=user["headers"]).status_code == 200


def test_wrong_code_is_refused_and_a_new_one_replaces_the_old(mail):
    user = register_and_login()
    first = _code(mail, user["email"])
    wrong = "000000" if first != "000000" else "111111"
    assert client.post(VERIFY, headers=user["headers"], json={"code": wrong}).status_code == 400
    assert client.post("/api/v1/auth/email/code", headers=user["headers"]).status_code == 204
    second = _code(mail, user["email"])
    if second != first:
        assert client.post(VERIFY, headers=user["headers"], json={"code": first}).status_code == 400
    _confirm(mail, user)


def test_a_squatter_gets_no_friend_requests_until_confirmed(mail):
    friend = register_and_login()
    _confirm(mail, friend)
    target = f"wanted-{uuid4().hex[:8]}@example.com"
    assert _ask(friend, target).status_code < 300
    squatter = register_and_login(email=target)
    assert client.get(f"{FRIENDS}/requests", headers=squatter["headers"]).status_code == 403
    assert _ask(squatter, friend["email"]).status_code == 403

    _confirm(mail, squatter)
    incoming = client.get(f"{FRIENDS}/requests", headers=squatter["headers"]).json()
    assert len(incoming if isinstance(incoming, list) else incoming["incoming"]) == 1


def test_google_owner_takes_back_an_unconfirmed_address(mail):
    user = register_and_login()
    claims = {"sub": uuid4().hex, "email": user["email"], "name": "Real Owner"}
    with SessionLocal() as db:
        owner, _tokens, is_new = social_login_from_claims(db, provider="google", claims=claims)
        assert str(owner.id) == user["user_id"] and not is_new
        assert owner.email_verified and owner.password_hash is None
        db.commit()
    login = client.post("/api/v1/auth/login", json={"email": user["email"], "password": user["password"]})
    assert login.status_code == 401


def test_password_reset_code_confirms_the_address_too(mail):
    user = register_and_login()
    client.post("/api/v1/auth/password/forgot", json={"email": user["email"]})
    body = {"email": user["email"], "code": _code(mail, user["email"]), "new_password": "a-brand-new-password"}
    assert client.post("/api/v1/auth/password/reset", json=body).status_code == 204
    assert _me(user)["email_verified"] is True


def test_nothing_is_asked_when_the_server_cannot_send_email():
    assert _me(register_and_login())["email_verified"] is True
