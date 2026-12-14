"""One text -> one JSON plan: nesting, one-job-per-query, off-topic handling and the 3-per-24h budget."""

from __future__ import annotations

import json
import re
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from unittest.mock import patch
from uuid import UUID

import pytest
from sqlalchemy import select, update

from app.core.config import settings
from app.db.session import SessionLocal
from app.models.ai_usage import AiQueryUsage
from app.services import ai_quota, throttle
from app.services.ai_llm import LlmError, LlmReply
from app.services.ai_parse import AiScopeError
from app.services.ai_plan import parse_plan, rs
from app.services.ai_rate_limit import reset_ai_rate_limits_for_tests
from app.services.ai_samples import render_samples
from tests.helpers import client, register_and_login


PLACEHOLDER = re.compile(r"\{[a-z_0-9]+\}")


def setup_function() -> None:
    throttle.reset_for_tests()
    reset_ai_rate_limits_for_tests()


def _reply(payload: dict) -> LlmReply:
    return LlmReply(content=json.dumps(payload), prompt_tokens=400, completion_tokens=120)


@contextmanager
def _paid_model(*replies: dict | Exception):
    """Pretend the hosted model answers with these replies, one per call, with the 3-per-24h budget on."""
    queue = list(replies)

    def fake(system: str, user: str, **_: object) -> LlmReply:
        item = queue.pop(0) if len(queue) > 1 else queue[0]
        if isinstance(item, Exception):
            raise item
        return _reply(item)

    with (
        patch.object(settings, "ai_quota_enforce", True),
        patch.object(settings, "ai_quota_limit", 3),
        patch("app.services.ai_plan.chat_json", side_effect=fake) as mocked,
    ):
        yield mocked


def _plan(headers: dict, text: str):
    return client.post("/api/v1/ai/plan", headers=headers, json={"text": text})


def _quota(headers: dict) -> dict:
    return client.get("/api/v1/ai/quota", headers=headers).json()


RESTAURANT_PLAN = {
    "relevant": True,
    "actions": [
        {"type": "create_account", "ref": "a1", "name": "Main bank account", "account_type": "bank"},
        {
            "type": "add_transaction",
            "account_ref": "a1",
            "amount": 5000,
            "category": "Restaurant",
            "note": "restaurant receipt",
            "paid_by": "me",
            "split": {"mode": "equal", "parts": [{"person": "me"}, {"person": "Ali"}, {"person": "Rehman"}]},
        },
    ],
    "deferred": [],
}


# ---------------------------------------------------------------------------
# Reading the model's JSON (no database)
# ---------------------------------------------------------------------------


def test_every_sample_json_is_a_valid_plan_and_placeholders_are_filled() -> None:
    samples = render_samples(["Zoya"], "HBL")
    assert len(samples) >= 12
    assert {s.level for s in samples} == {"simple", "nested", "question"}
    for sample in samples:
        assert not PLACEHOLDER.search(sample.text + json.dumps(sample.example_json)), sample.id
        plan = parse_plan(json.dumps(sample.example_json))
        assert plan.rejected == [], sample.id
        assert [a.type for a in plan.actions] == sample.steps, sample.id
    assert "Zoya" in next(s for s in samples if s.id == "restaurant-split").text


def test_a_question_riding_along_with_saves_is_not_run_but_handed_back() -> None:
    mixed = {
        "relevant": True,
        "actions": [
            *RESTAURANT_PLAN["actions"],
            {"type": "query_transactions", "filter": {"merchant": "Khaadi"}, "aggregate": "sum"},
        ],
        "deferred": ["how much did I spend at Khaadi?"],
    }
    plan = parse_plan(json.dumps(mixed))
    assert [a.type for a in plan.actions] == ["create_account", "add_transaction"]
    assert plan.deferred == ["how much did I spend at Khaadi?"]

    no_note = {**mixed, "deferred": []}
    assert parse_plan(json.dumps(no_note)).deferred  # still told, even if the model forgot to say what


def test_only_the_first_of_several_questions_is_kept() -> None:
    ask = {"type": "query_transactions", "filter": {"merchant": "a"}}
    plan = parse_plan(json.dumps({"relevant": True, "actions": [ask, {**ask, "filter": {"merchant": "b"}}]}))
    assert len(plan.actions) == 1 and plan.deferred


def test_a_plan_is_capped_and_unknown_steps_are_thrown_away() -> None:
    many = [{"type": "add_iou", "person": f"P{i}", "amount": 10} for i in range(12)]
    plan = parse_plan(json.dumps({"relevant": True, "actions": many}), max_actions=8)
    assert len(plan.actions) == 8 and any("left out" in d for d in plan.deferred)

    plan = parse_plan(
        json.dumps({"relevant": True, "actions": [{"type": "drop_table"}, {"type": "add_iou", "person": "Ali", "amount": 5}]})
    )
    assert [a.type for a in plan.actions] == ["add_iou"]
    assert plan.rejected and "drop_table" in plan.rejected[0]


def test_the_flat_split_form_from_the_notes_still_works() -> None:
    flat = {
        "relevant": True,
        "actions": [
            {"type": "add_transaction", "amount": 5000, "split_mode": "equal", "split_with": ["Ali", "Rehman"]}
        ],
    }
    action = parse_plan(json.dumps(flat)).actions[0]
    assert [p.person for p in action.split.parts] == ["me", "Ali", "Rehman"]


def test_a_reply_that_says_not_relevant_is_rejected_as_off_topic() -> None:
    with pytest.raises(AiScopeError):
        parse_plan(json.dumps({"relevant": False, "reason": "General knowledge", "actions": []}))


def test_money_is_formatted_without_trailing_zeros() -> None:
    assert rs(5000) == "Rs 5,000"
    assert rs(Decimal("1666.67")) == "Rs 1,666.67"


def test_only_times_and_token_counts_are_stored_never_the_text() -> None:
    assert {c.name for c in AiQueryUsage.__table__.columns} == {
        "id", "user_id", "created_at", "model", "prompt_tokens", "completion_tokens",
    }


# ---------------------------------------------------------------------------
# Plan -> preview -> apply
# ---------------------------------------------------------------------------


def test_create_account_then_split_receipt_is_one_query_one_json() -> None:
    headers = register_and_login()["headers"]
    with _paid_model(RESTAURANT_PLAN) as model:
        res = _plan(headers, "create a bank account called Main bank account, add restaurant receipt 5000 split with Ali and Rehman")
        assert model.call_count == 1  # one model call for the whole chain
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["kind"] == "write" and body["can_apply"] is True
    assert [s["type"] for s in body["steps"]] == ["create_account", "add_transaction"]
    shares = {line["name"]: Decimal(line["amount"]) for line in body["steps"][1]["split"]}
    assert shares == {"You": Decimal("1666.67"), "Ali": Decimal("1666.67"), "Rehman": Decimal("1666.66")}
    assert all(line["is_new_friend"] for line in body["steps"][1]["split"] if line["name"] != "You")
    assert body["quota"]["used"] == 1 and body["quota"]["remaining"] == 2
    assert client.get("/api/v1/accounts", headers=headers).json() == []  # preview wrote nothing

    applied = client.post("/api/v1/ai/plan/apply", headers=headers, json={"actions": body["actions"]})
    assert applied.status_code == 200, applied.text
    assert applied.json()["applied"] == 2 and not applied.json()["failed"]
    assert quota_used(headers) == 1  # applying does not cost another query

    accounts = client.get("/api/v1/accounts", headers=headers).json()
    assert [a["name"] for a in accounts] == ["Main bank account"]
    assert Decimal(accounts[0]["balance"]) == Decimal("-5000.00")
    owed = {
        i["person_name"]: Decimal(i["remaining_amount"])
        for i in client.get("/api/v1/ious", headers=headers).json()
        if i["direction"] == "they_owe"
    }
    assert owed == {"Ali": Decimal("1666.67"), "Rehman": Decimal("1666.66")}


def quota_used(headers: dict) -> int:
    return _quota(headers)["used"]


def test_a_plan_with_a_problem_cannot_be_applied_and_writes_nothing() -> None:
    headers = register_and_login()["headers"]
    bad = {
        "relevant": True,
        "actions": [
            {"type": "create_account", "ref": "a1", "name": "Wallet", "account_type": "wallet"},
            {
                "type": "add_transaction", "account_ref": "a1", "amount": 1000,
                "split": {"mode": "percent", "parts": [{"person": "me", "percent": 50}, {"person": "Ali", "percent": 30}]},
            },
        ],
    }
    with _paid_model(bad):
        body = _plan(headers, "wallet and a 1000 split 50 30").json()
    assert body["can_apply"] is False
    assert any("100" in issue for issue in body["steps"][1]["issues"])
    res = client.post("/api/v1/ai/plan/apply", headers=headers, json={"actions": body["actions"]})
    assert res.json()["failed"] is True and res.json()["applied"] == 0
    assert client.get("/api/v1/accounts", headers=headers).json() == []


def test_a_friend_who_paid_becomes_what_you_owe_and_a_trip_chain_runs_in_order() -> None:
    headers = register_and_login()["headers"]
    trip = {
        "relevant": True,
        "actions": [
            {"type": "create_account", "ref": "a1", "name": "Cash", "account_type": "cash", "opening_balance": 50000},
            {"type": "create_trip", "ref": "t1", "name": "Skardu", "members": ["Ali", "Rehman", "Sara"]},
            {
                "type": "add_transaction", "trip_ref": "t1", "account_ref": "a1", "amount": 24000, "note": "hotel",
                "paid_by": "Ali",
                "split": {"mode": "equal", "parts": ["me", "Ali", "Rehman", "Sara"]},
            },
            {
                "type": "add_transaction", "trip_ref": "t1", "account_ref": "a1", "amount": 9000, "note": "fuel",
                "paid_by": "me",
                "split": {"mode": "equal", "parts": ["me", "Ali", "Rehman", "Sara"]},
            },
        ],
    }
    with _paid_model(trip):
        body = _plan(headers, "Skardu trip: Ali paid 24000 for the hotel, I paid 9000 fuel, split 4 ways").json()
    assert body["can_apply"] is True, body
    assert "You owe Ali Rs 6,000" in body["steps"][2]["summary"]
    applied = client.post("/api/v1/ai/plan/apply", headers=headers, json={"actions": body["actions"]}).json()
    assert applied["applied"] == 4 and not applied["failed"]

    ious = client.get("/api/v1/ious", headers=headers).json()
    by = {(i["person_name"], i["direction"]): Decimal(i["remaining_amount"]) for i in ious}
    assert by[("Ali", "i_owe")] == Decimal("6000.00")  # hotel share
    assert by[("Ali", "they_owe")] == Decimal("2250.00")  # fuel share
    assert by[("Sara", "they_owe")] == Decimal("2250.00")
    account = client.get("/api/v1/accounts", headers=headers).json()[0]
    assert Decimal(account["balance"]) == Decimal("41000.00")  # only the fuel left the account


def test_a_question_is_answered_from_the_ledger_and_changes_nothing() -> None:
    headers = register_and_login()["headers"]
    client.post("/api/v1/accounts", headers=headers, json={"name": "Cash", "account_type": "cash", "opening_balance": "9000"})
    account = client.get("/api/v1/accounts", headers=headers).json()[0]
    for amount, merchant in (("1200.00", "Khaadi"), ("800.00", "Khaadi"), ("500.00", "Other")):
        res = client.post(
            "/api/v1/transactions/expenses",
            headers=headers,
            json={"account_id": account["id"], "amount": amount, "merchant": merchant, "occurred_on": "2026-12-05"},
        )
        assert res.status_code == 201, res.text
    ask = {"relevant": True, "actions": [{"type": "query_transactions", "filter": {"merchant": "Khaadi"}, "aggregate": "sum"}]}
    with _paid_model(ask):
        body = _plan(headers, "how much have I spent at Khaadi").json()
    assert body["kind"] == "query" and body["can_apply"] is False
    assert Decimal(body["steps"][0]["result"]["total"]) == Decimal("2000.00")
    assert body["steps"][0]["result"]["count"] == 2


def test_a_question_added_to_saves_comes_back_as_its_own_suggestion() -> None:
    headers = register_and_login()["headers"]
    mixed = {
        "relevant": True,
        "actions": [
            {"type": "create_account", "name": "Cash Wallet", "account_type": "cash"},
            {"type": "query_transactions", "filter": {"merchant": "Khaadi"}, "aggregate": "sum"},
        ],
        "deferred": ["how much did I spend at Khaadi?"],
    }
    with _paid_model(mixed):
        body = _plan(headers, "create Cash Wallet, also how much did I spend at Khaadi?").json()
    assert body["kind"] == "write" and [s["type"] for s in body["steps"]] == ["create_account"]
    assert body["deferred"] == ["how much did I spend at Khaadi?"]
    assert body["quota"]["used"] == 1  # the deferred question has not been charged yet


# ---------------------------------------------------------------------------
# Scope: off-topic text is discarded but still counted
# ---------------------------------------------------------------------------


def test_off_topic_text_is_discarded_and_still_counts_as_a_query() -> None:
    headers = register_and_login()["headers"]
    with _paid_model(RESTAURANT_PLAN) as model:
        res = _plan(headers, "what is a quantum computer")
        assert res.status_code == 422
        assert "counted" in res.json()["detail"] and "2 left" in res.json()["detail"]
        assert model.call_count == 0  # caught before spending any tokens
    assert _quota(headers)["used"] == 1


def test_a_model_that_judges_the_text_unrelated_is_discarded_and_counted() -> None:
    headers = register_and_login()["headers"]
    sneaky = "my rent 500 explain how photosynthesis works"  # passes the keyword check
    with _paid_model({"relevant": False, "reason": "Not a money entry", "actions": [], "deferred": []}):
        res = _plan(headers, sneaky)
    assert res.status_code == 422 and "Not a money entry" in res.json()["detail"]
    assert _quota(headers)["used"] == 1


def test_a_model_failure_does_not_cost_the_user_a_query() -> None:
    headers = register_and_login()["headers"]
    with _paid_model(LlmError("The AI provider is busy.", status_code=503)):
        res = _plan(headers, "lunch 500")
    assert res.status_code == 503 and "not charged" in res.json()["detail"]
    assert _quota(headers)["used"] == 0

    garbage = LlmReply(content="I am not JSON", prompt_tokens=10, completion_tokens=5)
    with (
        patch.object(settings, "ai_quota_enforce", True),
        patch("app.services.ai_plan.chat_json", return_value=garbage) as model,
    ):
        res = _plan(headers, "lunch 500")
    assert res.status_code == 502 and model.call_count == 2  # one retry, then give up
    assert _quota(headers)["used"] == 0


# ---------------------------------------------------------------------------
# The 3-in-24-hours budget
# ---------------------------------------------------------------------------


def _backdate(user_id: str, *, hours_ago: float, only_oldest: bool = True) -> None:
    with SessionLocal() as db:
        rows = db.scalars(
            select(AiQueryUsage).where(AiQueryUsage.user_id == UUID(user_id)).order_by(AiQueryUsage.created_at.asc())
        ).all()
        target = rows[:1] if only_oldest else rows
        for row in target:
            db.execute(
                update(AiQueryUsage)
                .where(AiQueryUsage.id == row.id)
                .values(created_at=datetime.now(timezone.utc) - timedelta(hours=hours_ago))
            )
        db.commit()


def test_three_queries_then_blocked_until_a_slot_is_24_hours_old() -> None:
    session = register_and_login()
    headers = session["headers"]
    with _paid_model(RESTAURANT_PLAN):
        for _ in range(3):
            assert _plan(headers, "restaurant 5000 split with Ali").status_code == 200
        quota = _quota(headers)
        assert (quota["used"], quota["remaining"], quota["limit"]) == (3, 0, 3)
        assert quota["next_available_at"] is not None

        blocked = _plan(headers, "restaurant 5000 split with Ali")
        assert blocked.status_code == 429
        assert "next one is available in" in blocked.json()["detail"]
        assert blocked.headers.get("retry-after")

        # 23h59m after the first query: still blocked. A minute later: one slot is back.
        _backdate(session["user_id"], hours_ago=23.98)
        assert _plan(headers, "restaurant 5000 split with Ali").status_code == 429
        _backdate(session["user_id"], hours_ago=24.02)
        assert _quota(headers)["remaining"] == 1
        assert _plan(headers, "restaurant 5000 split with Ali").status_code == 200
        assert _plan(headers, "restaurant 5000 split with Ali").status_code == 429


def test_everyone_has_their_own_budget() -> None:
    first, second = register_and_login()["headers"], register_and_login()["headers"]
    with _paid_model(RESTAURANT_PLAN):
        for _ in range(3):
            _plan(first, "restaurant 5000 split with Ali")
        assert _plan(first, "restaurant 5000 split with Ali").status_code == 429
        assert _plan(second, "restaurant 5000 split with Ali").status_code == 200


def test_the_local_free_model_is_not_limited_unless_asked() -> None:
    headers = register_and_login()["headers"]
    with patch.object(settings, "llm_provider", "ollama"), patch.object(settings, "ai_quota_enforce", None):
        assert _quota(headers)["enforced"] is False
    with patch.object(settings, "llm_provider", "openai"), patch.object(settings, "ai_quota_enforce", None):
        assert _quota(headers)["enforced"] is True


def test_applying_a_plan_is_blocked_while_sample_data_is_on() -> None:
    headers = register_and_login()["headers"]
    client.post("/api/v1/onboarding/sample-data/populate", headers=headers, json={"country_code": "PK"})
    res = client.post(
        "/api/v1/ai/plan/apply",
        headers=headers,
        json={"actions": [{"type": "add_iou", "person": "Ali", "amount": 10}]},
    )
    assert res.status_code == 409


def test_suggested_queries_use_the_users_own_friends_and_account() -> None:
    headers = register_and_login()["headers"]
    client.post("/api/v1/accounts", headers=headers, json={"name": "Meezan", "account_type": "bank"})
    client.post("/api/v1/people", headers=headers, json={"display_name": "Zoya"})
    res = client.get("/api/v1/ai/samples", headers=headers)
    assert res.status_code == 200
    items = {s["id"]: s for s in res.json()}
    assert "Zoya" in items["restaurant-split"]["text"] and "Meezan" in items["lunch-single"]["text"]
    assert {s["level"] for s in items.values()} == {"simple", "nested", "question"}
