"""Free plan limits: the server refuses one more, and never hides what is already there."""

from __future__ import annotations

from datetime import date, timedelta
from unittest.mock import patch

import pytest
from sqlalchemy import delete

from app.core.config import get_settings, settings
from app.db.session import SessionLocal
from app.models.app_config import AppConfig
from app.services import ai_quota, plan
from app.services.ai_plan import preview_actions, parse_plan
from app.services.reminders import reset_reminder_cooldowns_for_tests
from app.models.user import User
from tests.helpers import client, create_account, create_category, register_and_login

API = "/api/v1"


@pytest.fixture(autouse=True)
def _limits_on():
    with patch.object(settings, "plan_limits_enforce", True):
        yield


def _plus(user: dict) -> None:
    with SessionLocal() as db:
        db.get(User, user["user_id"]).plan = "plus"
        db.commit()


def _trip(headers, name):
    return client.post(f"{API}/groups", headers=headers, json={"name": name, "group_type": "trip"})


def _rule(headers, account_id, name):
    return client.post(
        f"{API}/recurring",
        headers=headers,
        json={
            "account_id": account_id,
            "txn_type": "expense",
            "amount": "100",
            "merchant": name,
            "frequency": "monthly",
            "start_on": date.today().isoformat(),
        },
    )


def test_two_active_trips_and_settling_one_frees_a_place() -> None:
    user = register_and_login()
    headers = user["headers"]
    first = _trip(headers, "One")
    assert first.status_code == 201, first.text
    assert _trip(headers, "Two").status_code == 201

    third = _trip(headers, "Three")
    assert third.status_code == 402, third.text
    assert third.json()["detail"].startswith("The free plan has 2 active trips")
    assert len(client.get(f"{API}/groups", headers=headers).json()) == 2

    settled = client.post(f"{API}/groups/{first.json()['id']}/settle", headers=headers, json={})
    assert settled.status_code == 200, settled.text
    assert _trip(headers, "Three").status_code == 201


def test_plus_has_no_limits_and_going_back_hides_nothing() -> None:
    user = register_and_login()
    _plus(user)
    for name in ("One", "Two", "Three", "Four"):
        assert _trip(user["headers"], name).status_code == 201
    body = client.get(f"{API}/plan", headers=user["headers"]).json()
    assert body["plan"] == "plus" and body["limits"]["trips"] is None

    with SessionLocal() as db:
        db.get(User, user["user_id"]).plan = "free"
        db.commit()
    assert len(client.get(f"{API}/groups", headers=user["headers"]).json()) == 4
    assert _trip(user["headers"], "Five").status_code == 402


def test_repeating_payments_count_only_the_running_ones() -> None:
    headers = register_and_login()["headers"]
    cash = create_account(headers)
    rules = [_rule(headers, cash["id"], f"Bill {n}") for n in range(3)]
    assert [r.status_code for r in rules] == [201, 201, 201]
    assert _rule(headers, cash["id"], "Fourth").status_code == 402

    first = rules[0].json()["id"]
    paused = client.patch(f"{API}/recurring/{first}", headers=headers, json={"is_active": False})
    assert paused.status_code == 200, paused.text
    assert _rule(headers, cash["id"], "Fourth").status_code == 201
    resumed = client.patch(f"{API}/recurring/{first}", headers=headers, json={"is_active": True})
    assert resumed.status_code == 402, resumed.text
    renamed = client.patch(f"{API}/recurring/{first}", headers=headers, json={"merchant": "Still editable"})
    assert renamed.status_code == 200, renamed.text


def test_three_budgets_a_month_and_changing_one_is_still_allowed() -> None:
    headers = register_and_login()["headers"]
    cats = [create_category(headers, name=f"Cat {n}")["id"] for n in range(4)]

    def budget(cat, month=5, amount="100"):
        body = {"category_id": cat, "year": 2030, "month": month, "limit_amount": amount}
        return client.post(f"{API}/budgets", headers=headers, json=body)

    assert [budget(c).status_code for c in cats[:3]] == [201, 201, 201]
    assert budget(cats[3]).status_code == 402
    assert budget(cats[0], amount="900").status_code == 201  # the same category again changes it
    assert budget(cats[3], month=6).status_code == 201  # a new month starts again


def test_two_savings_goals() -> None:
    headers = register_and_login()["headers"]

    def goal(name):
        return client.post(f"{API}/savings", headers=headers, json={"name": name, "target_amount": "1000"})

    assert goal("A").status_code == 201
    assert goal("B").status_code == 201
    refused = goal("C")
    assert refused.status_code == 402, refused.text
    assert client.get(f"{API}/plan", headers=headers).json()["used"]["goals"] == 2


def test_reports_go_back_three_months() -> None:
    user = register_and_login()
    headers = user["headers"]
    start = plan.earliest_report_day()
    older = start - timedelta(days=1)
    ok = client.get(f"{API}/reports/monthly?year={start.year}&month={start.month}", headers=headers)
    assert ok.status_code == 200, ok.text
    assert client.get(f"{API}/reports/monthly?year={older.year}&month={older.month}", headers=headers).status_code == 402
    span = f"{API}/reports/range?date_from={older.isoformat()}&date_to={date.today().isoformat()}"
    assert client.get(span, headers=headers).status_code == 402
    _plus(user)
    assert client.get(span, headers=headers).status_code == 200


@pytest.mark.parametrize(
    ("today", "expected"),
    [
        (date(2026, 12, 30), date(2026, 10, 1)),
        (date(2027, 1, 15), date(2026, 11, 1)),
        (date(2027, 2, 1), date(2026, 11, 1)),  # a day's grace for phones still in January
        (date(2027, 2, 2), date(2026, 12, 1)),
    ],
)
def test_earliest_report_day(today: date, expected: date) -> None:
    assert plan.earliest_report_day(today) == expected


def test_five_reminders_a_month() -> None:
    reset_reminder_cooldowns_for_tests()
    sender = register_and_login()
    headers = sender["headers"]
    friends = []
    for n in range(6):
        other = register_and_login(email=None, full_name=f"Friend {n}")
        person = client.post(
            f"{API}/people", headers=headers, json={"display_name": f"Friend {n}", "email": other["email"]}
        )
        assert person.status_code == 201, person.text
        iou = client.post(
            f"{API}/ious",
            headers=headers,
            json={"person_id": person.json()["id"], "direction": "they_owe", "amount": "50"},
        )
        assert iou.status_code == 201, iou.text
        friends.append(person.json()["id"])

    with patch("app.services.mailer.send_email_background"):
        sent = [client.post(f"{API}/people/{p}/remind", headers=headers) for p in friends]
    assert [r.status_code for r in sent] == [200, 200, 200, 200, 200, 402], sent[-1].text
    assert "free reminders" in sent[-1].json()["detail"]
    assert client.get(f"{API}/plan", headers=headers).json()["used"]["reminders"] == 5
    # The WhatsApp text is not limited.
    assert client.get(f"{API}/people/{friends[5]}/reminder", headers=headers).status_code == 200


def test_ai_allowance_depends_on_the_plan() -> None:
    user = register_and_login()
    with patch.object(settings, "ai_quota_enforce", True), patch.object(settings, "ai_quota_limit", 3):
        with SessionLocal() as db:
            assert ai_quota.quota_status(db, user["user_id"]).limit == 3
        _plus(user)
        with SessionLocal() as db:
            assert ai_quota.quota_status(db, user["user_id"]).limit == 50


def test_assistant_preview_says_what_will_not_fit() -> None:
    user = register_and_login()
    assert _trip(user["headers"], "One").status_code == 201
    parsed = parse_plan(
        '{"relevant": true, "actions": ['
        '{"type": "create_trip", "name": "Two"}, {"type": "create_trip", "name": "Three"}]}'
    )
    with SessionLocal() as db:
        steps = preview_actions(db, db.get(User, user["user_id"]), parsed.actions)
    assert steps[0].issues == []
    assert steps[1].issues and steps[1].issues[0].startswith("The free plan has 2 active trips")


def test_admin_can_grant_plus(monkeypatch) -> None:
    user = register_and_login()
    monkeypatch.setenv("ADMIN_API_KEY", "test-admin-key")
    get_settings.cache_clear()
    res = client.post(
        f"{API}/admin/data/set-plan",
        headers={"X-Admin-Key": "test-admin-key"},
        json={"email": user["email"], "plan": "plus"},
    )
    get_settings.cache_clear()
    assert res.status_code == 200, res.text
    assert client.get(f"{API}/plan", headers=user["headers"]).json()["plan"] == "plus"


def test_limits_can_be_switched_off() -> None:
    headers = register_and_login()["headers"]
    with patch.object(settings, "plan_limits_enforce", False):
        assert [_trip(headers, n).status_code for n in "ABC"] == [201, 201, 201]
        assert client.get(f"{API}/plan", headers=headers).json()["limits"]["trips"] is None


def test_admin_switches_the_limits_without_a_redeploy(monkeypatch) -> None:
    headers = register_and_login()["headers"]
    monkeypatch.setenv("ADMIN_API_KEY", "test-admin-key")
    get_settings.cache_clear()
    admin = {"X-Admin-Key": "test-admin-key"}
    url = f"{API}/admin/config/plan-limits"
    try:
        with patch.object(settings, "plan_limits_enforce", False):  # the shipped default
            assert client.get(url, headers=admin).json() == {"enabled": False, "source": "default"}
            assert [_trip(headers, n).status_code for n in "ABC"] == [201, 201, 201]

            on = client.put(url, headers=admin, json={"enabled": True})
            assert on.json() == {"enabled": True, "source": "saved"}, on.text
            assert client.get(f"{API}/plan", headers=headers).json()["enabled"] is True
            assert _trip(headers, "D").status_code == 402

            assert client.put(url, headers=admin, json={"enabled": False}).status_code == 200
            assert _trip(headers, "D").status_code == 201
            assert client.put(url, json={"enabled": True}).status_code == 401
    finally:
        with SessionLocal() as db:
            db.execute(delete(AppConfig).where(AppConfig.key == plan.LIMITS_KEY))
            db.commit()
        get_settings.cache_clear()
