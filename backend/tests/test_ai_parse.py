from __future__ import annotations

import json
from datetime import date, timedelta
from decimal import Decimal
from unittest.mock import patch
from uuid import UUID

from fastapi.testclient import TestClient

from app.db.session import SessionLocal
from app.main import app
from app.services.ai_ask import _rule_intent, resolve_period
from app.services.ai_nudges import build_nudges
from app.services.ai_parse import AiParseError, heuristic_items, resolve_item
from app.services.ai_rate_limit import reset_ai_rate_limits_for_tests
from tests.ai_eval.catalog import ACCOUNTS, PEOPLE, TODAY, make_catalog
from tests.helpers import create_account, create_category, register_and_login

client = TestClient(app)

LLM_DOWN = patch("app.services.ai_parse.call_ollama", side_effect=AiParseError("down", status_code=503))


def setup_function() -> None:
    reset_ai_rate_limits_for_tests()


# --- pure (no DB) ---------------------------------------------------------


def test_split_paid_by_friend_becomes_iou_for_my_share() -> None:
    catalog = make_catalog()
    [raw] = heuristic_items("Ali paid dinner 3000 split with me and Sara", catalog, TODAY)
    draft = resolve_item(raw, catalog)
    assert draft.kind == "iou"
    assert draft.iou_direction == "i_owe"
    assert draft.amount == Decimal("1000.00")
    assert draft.person and draft.person.person_id == PEOPLE["Ali Khan"]


def test_unknown_split_person_has_no_id() -> None:
    catalog = make_catalog()
    [raw] = heuristic_items("Lunch 850 with Hamza split", catalog, TODAY)
    draft = resolve_item(raw, catalog)
    assert [(p.person_id, p.name) for p in draft.split_with] == [(None, "Hamza")]


def test_memory_does_not_override_explicit_account() -> None:
    catalog = make_catalog()
    [raw] = heuristic_items("imtiaz 3200 cash", catalog, TODAY)
    draft = resolve_item(raw, catalog)
    assert draft.memory_applied is True
    assert draft.account_id == ACCOUNTS["Cash"]


def test_ask_period_and_intent_rules() -> None:
    assert resolve_period("spent this month", TODAY).start == date(2026, 12, 1)
    last_month = resolve_period("food last month", TODAY)
    assert (last_month.start, last_month.end) == (date(2026, 11, 1), date(2026, 12, 1))
    assert resolve_period("pichle hafte kitna kharcha", TODAY).start == date(2026, 11, 30)
    assert resolve_period("spend in may", TODAY).start == date(2026, 5, 1)
    assert resolve_period("may I see food spend", TODAY).label == "this month"
    assert resolve_period("last 7 days", TODAY).start == date(2026, 12, 4)
    assert _rule_intent("Who owes me money?") == "owed_to_me"
    assert _rule_intent("do I owe anyone") == "i_owe"
    assert _rule_intent("how much did I spend on food") == "spend_total"
    assert _rule_intent("top categories this month") == "top_categories"
    assert _rule_intent("where did I spend most") == "top_merchants"
    assert _rule_intent("HBL balance") == "balance"
    assert _rule_intent("budget status") == "budget_status"


# --- API ------------------------------------------------------------------


def test_ai_endpoints_require_auth() -> None:
    assert client.post("/api/v1/ai/parse-expense", json={"text": "lunch 500"}).status_code == 401
    assert client.post("/api/v1/ai/ask", json={"question": "who owes me"}).status_code == 401
    assert client.get("/api/v1/ai/nudges").status_code == 401
    assert client.get("/api/v1/ai/memory").status_code == 401


def test_new_user_without_accounts() -> None:
    ctx = register_and_login()
    headers = ctx["headers"]
    with patch("app.api.v1.ai.check_llm_reachable", return_value=False):
        status = client.get("/api/v1/ai/status", headers=headers).json()
    assert status["llm_reachable"] is False and status["fallback_heuristic"] is True and status["model"]

    with LLM_DOWN:
        res = client.post("/api/v1/ai/parse-expense", headers=headers, json={"text": "lunch 200"})
    assert res.status_code == 400 and "account" in res.json()["detail"].lower()

    assert client.post("/api/v1/ai/parse-expense", headers=headers, json={"text": "   "}).status_code == 422
    assert client.get("/api/v1/ai/nudges", headers=headers).json() == []


def test_parse_scope_llm_and_fallback() -> None:
    ctx = register_and_login()
    headers = ctx["headers"]
    jazz = create_account(headers, name="JazzCash")
    cash = create_account(headers, name="Cash")
    groceries = create_category(headers, name="Groceries")
    create_category(headers, name="Food")
    create_category(headers, name="Transport")

    off_topic = client.post("/api/v1/ai/parse", headers=headers, json={"text": "Explain quantum mechanics briefly"})
    assert off_topic.status_code == 422
    assert "transaction" in off_topic.json()["detail"].lower() or "split" in off_topic.json()["detail"].lower()

    with LLM_DOWN:
        res = client.post(
            "/api/v1/ai/parse-expense",
            headers=headers,
            json={"text": "Careem 850 today from JazzCash and lunch 600 cash"},
        )
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["source"] == "heuristic"
    assert [d["amount"] for d in body["drafts"]] == ["850.00", "600.00"]
    assert [d["account_id"] for d in body["drafts"]] == [jazz["id"], cash["id"]]
    assert body["drafts"][0]["occurred_on"] == date.today().isoformat()

    yesterday = (date.today() - timedelta(days=1)).isoformat()
    llm_json = json.dumps({
        "relevant": True,
        "rejection_reason": None,
        "items": [{
            "kind": "expense", "amount": 1200, "occurred_on": yesterday, "merchant": "Imtiaz",
            "account": "Cash", "category": "Groceries", "people": [], "split": False, "confidence": 0.91,
        }],
    })
    with patch("app.services.ai_parse.call_ollama", return_value=llm_json) as mocked:
        res = client.post("/api/v1/ai/parse-expense", headers=headers, json={"text": "Imtiaz 1200 yesterday on Cash"})
    assert res.status_code == 200, res.text
    mocked.assert_called_once()
    body = res.json()
    assert body["source"] == "llm" and body["model"]
    [draft] = body["drafts"]
    assert draft["amount"] == "1200.00" and draft["merchant"] == "Imtiaz"
    assert draft["occurred_on"] == yesterday
    assert draft["account_id"] == cash["id"] and draft["category_id"] == groceries["id"]
    assert draft["confidence"] == 0.91

    rejected = json.dumps({"relevant": False, "rejection_reason": "Not a transaction or split.", "items": []})
    with patch("app.services.ai_parse.call_ollama", return_value=rejected):
        res = client.post("/api/v1/ai/parse-expense", headers=headers, json={"text": "Chapter 42 about 1905 relativity"})
    assert res.status_code == 422

    with (
        patch("app.services.ai_parse.settings.llm_fallback_heuristic", False),
        patch("app.services.ai_parse.call_ollama", side_effect=AiParseError("Local LLM unreachable", status_code=503)),
    ):
        res = client.post("/api/v1/ai/parse-expense", headers=headers, json={"text": "coffee 300"})
    assert res.status_code == 503 and "LLM" in res.json()["detail"]


def test_split_transfer_iou_learn_ask_and_nudges() -> None:
    ctx = register_and_login()
    headers = ctx["headers"]
    hbl = create_account(headers, name="HBL Current", account_type="bank", opening="50000.00")
    jazz = create_account(headers, name="JazzCash", account_type="wallet", opening="1000.00")
    groceries = create_category(headers, name="Groceries")
    create_category(headers, name="Food")
    ali = client.post("/api/v1/people", headers=headers, json={"display_name": "Ali Khan"})
    assert ali.status_code in (200, 201), ali.text
    ali_id = ali.json()["id"]

    with LLM_DOWN:
        res = client.post(
            "/api/v1/ai/parse",
            headers=headers,
            json={"text": "Dinner 3000 split with Ali from HBL; HBL se JazzCash 2000 bheje; Sara owes me 500"},
        )
    assert res.status_code == 200, res.text
    split, transfer, iou = res.json()["drafts"]
    assert split["kind"] == "expense" and split["split_with"] == [{"person_id": ali_id, "name": "Ali Khan"}]
    assert transfer["kind"] == "transfer"
    assert (transfer["account_id"], transfer["to_account_id"]) == (hbl["id"], jazz["id"])
    assert iou["kind"] == "iou" and iou["iou_direction"] == "they_owe"
    assert iou["person"] == {"person_id": None, "name": "Sara"}

    sara = client.post("/api/v1/people", headers=headers, json={"display_name": "Sara"}).json()
    assert client.post("/api/v1/transfers", headers=headers, json={
        "from_account_id": transfer["account_id"], "to_account_id": transfer["to_account_id"],
        "amount": transfer["amount"], "occurred_on": transfer["occurred_on"],
    }).status_code in (200, 201)
    assert client.post("/api/v1/ious", headers=headers, json={
        "person_id": sara["id"], "direction": iou["iou_direction"], "amount": iou["amount"],
    }).status_code in (200, 201)

    owed = client.post("/api/v1/ai/ask", headers=headers, json={"question": "Who owes me?"})
    assert owed.status_code == 200, owed.text
    assert owed.json()["intent"] == "owed_to_me"
    assert Decimal(owed.json()["total"]) == Decimal("500")
    assert owed.json()["rows"][0]["label"] == "Sara"

    balance = client.post("/api/v1/ai/ask", headers=headers, json={"question": "what's my JazzCash balance"}).json()
    assert balance["intent"] == "balance" and Decimal(balance["total"]) == Decimal("3000")

    learned = client.post("/api/v1/ai/learn", headers=headers, json={
        "merchant": "Imtiaz Super Market", "category_id": groceries["id"], "account_id": hbl["id"],
    })
    assert learned.status_code == 200, learned.text
    with LLM_DOWN:
        parsed = client.post("/api/v1/ai/parse", headers=headers, json={"text": "imtiaz super market 4200"}).json()
    [draft] = parsed["drafts"]
    assert draft["memory_applied"] is True
    assert draft["category_id"] == groceries["id"] and draft["account_id"] == hbl["id"]

    created = client.post("/api/v1/transactions/expenses", headers=headers, json={
        "account_id": draft["account_id"], "amount": draft["amount"], "occurred_on": draft["occurred_on"],
        "merchant": draft["merchant"], "category_id": draft["category_id"],
    })
    assert created.status_code == 201, created.text
    spent = client.post("/api/v1/ai/ask", headers=headers, json={"question": "How much did I spend on groceries this month?"}).json()
    assert spent["intent"] == "spend_total" and Decimal(spent["total"]) == Decimal("4200")

    assert client.post("/api/v1/ai/ask", headers=headers, json={"question": "tell me about quantum physics"}).status_code == 422

    memories = client.get("/api/v1/ai/memory", headers=headers).json()
    assert len(memories) == 1 and memories[0]["category_name"] == "Groceries"
    assert client.delete(f"/api/v1/ai/memory/{memories[0]['id']}", headers=headers).status_code == 204
    assert client.delete(f"/api/v1/ai/memory/{memories[0]['id']}", headers=headers).status_code == 404

    nudges_now = client.get("/api/v1/ai/nudges", headers=headers)
    assert nudges_now.status_code == 200
    assert all(n["kind"] != "quiet" for n in nudges_now.json())
    with SessionLocal() as db:
        later = build_nudges(db, UUID(ctx["user_id"]), today=date.today() + timedelta(days=5))
    assert any(n.kind == "quiet" and n.action_url == "/expenses/ai" for n in later)
