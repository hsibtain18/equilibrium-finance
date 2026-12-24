"""Forgot password by emailed code."""

import re

import pytest

from app.services import mailer, throttle
from tests.helpers import client, register_and_login

FORGOT = "/api/v1/auth/password/forgot"
RESET = "/api/v1/auth/password/reset"
NEW_PASSWORD = "a-brand-new-password"


@pytest.fixture
def mail(monkeypatch):
    sent: list[mailer.Outgoing] = []
    monkeypatch.setattr(mailer, "mail_configured", lambda: True)
    monkeypatch.setattr(mailer, "send_email_background", sent.append)
    throttle.reset_for_tests()
    return sent


def _code(sent: list) -> str:
    return re.search(r"Your code is (\d{6})", sent[-1].text).group(1)


def _login(email: str, password: str) -> int:
    return client.post("/api/v1/auth/login", json={"email": email, "password": password}).status_code


def test_code_sets_a_new_password_once(mail):
    user = register_and_login()
    assert client.post(FORGOT, json={"email": user["email"]}).status_code == 204
    body = {"email": user["email"], "code": _code(mail), "new_password": NEW_PASSWORD}

    assert client.post(RESET, json=body).status_code == 204
    assert _login(user["email"], NEW_PASSWORD) == 200
    assert _login(user["email"], user["password"]) == 401
    assert client.post(RESET, json=body).status_code == 400  # used up


def test_wrong_guesses_burn_the_code(mail):
    user = register_and_login()
    client.post(FORGOT, json={"email": user["email"]})
    code = _code(mail)
    wrong = "000000" if code != "000000" else "111111"
    for _ in range(5):
        res = client.post(RESET, json={"email": user["email"], "code": wrong, "new_password": NEW_PASSWORD})
        assert res.status_code == 400
    res = client.post(RESET, json={"email": user["email"], "code": code, "new_password": NEW_PASSWORD})
    assert res.status_code == 400
    assert _login(user["email"], user["password"]) == 200


def test_unknown_email_looks_the_same_and_sends_nothing(mail):
    assert client.post(FORGOT, json={"email": "nobody-here@example.com"}).status_code == 204
    assert mail == []


def test_says_so_when_the_server_has_no_email(monkeypatch):
    monkeypatch.setattr(mailer, "mail_configured", lambda: False)
    assert client.post(FORGOT, json={"email": "someone@example.com"}).status_code == 503
