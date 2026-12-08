from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal
from unittest.mock import patch
from uuid import uuid4

from fastapi.testclient import TestClient

from app.main import app
from app.services.ai_parse import heuristic_parse
from app.services.ai_rate_limit import reset_ai_rate_limits_for_tests
from tests.helpers import create_account, create_category, register_and_login

client = TestClient(app)


def setup_function() -> None:
    reset_ai_rate_limits_for_tests()


def test_heuristic_parse_nayatel_yesterday() -> None:
    account_id = uuid4()
    food_id = uuid4()
    draft = heuristic_parse(
        "Nayatel 3500 yesterday",
        accounts=[(account_id, "HBL Current")],
        categories=[(food_id, "Utilities", "expense")],
        today=date(2026, 3, 8),
    )
    assert draft.amount == Decimal("3500.00")
    assert draft.merchant and "Nayatel" in draft.merchant
    assert draft.occurred_on == date(2026, 3, 7)
    assert draft.txn_type == "expense"


def test_parse_expense_requires_auth() -> None:
    res = client.post("/api/v1/ai/parse-expense", json={"text": "lunch 500"})
    assert res.status_code == 401


def test_parse_expense_heuristic_when_llm_down() -> None:
    ctx = register_and_login()
    headers = ctx["headers"]
    account = create_account(headers, name="JazzCash")
    create_category(headers, name="Food")

    with patch("app.services.ai_parse.call_ollama", side_effect=ConnectionError("down")):
        res = client.post(
            "/api/v1/ai/parse-expense",
            headers=headers,
            json={"text": "Careem lunch 850 today from JazzCash"},
        )
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["source"] == "heuristic"
    assert body["raw_text"].startswith("Careem")
    draft = body["draft"]
    assert draft["amount"] == "850.00"
    assert draft["account_id"] == account["id"]
    assert draft["occurred_on"] == date.today().isoformat()
    assert "Careem" in (draft["merchant"] or "")


def test_parse_expense_uses_llm_when_available() -> None:
    ctx = register_and_login()
    headers = ctx["headers"]
    account = create_account(headers, name="Cash")
    category = create_category(headers, name="Groceries")
    yesterday = (date.today() - timedelta(days=1)).isoformat()

    llm_json = (
        '{"relevant":true,"txn_type":"expense","amount":1200,"occurred_on":"%s",'
        '"merchant":"Imtiaz","note":null,"account_hint":"Cash",'
        '"category_hint":"Groceries","confidence":0.91,"rejection_reason":null}'
    ) % yesterday

    with patch("app.services.ai_parse.call_ollama", return_value=llm_json) as mocked:
        res = client.post(
            "/api/v1/ai/parse-expense",
            headers=headers,
            json={"text": "Imtiaz 1200 yesterday on Cash"},
        )
    assert res.status_code == 200, res.text
    mocked.assert_called_once()
    body = res.json()
    assert body["source"] == "llm"
    assert body["model"]
    draft = body["draft"]
    assert draft["amount"] == "1200.00"
    assert draft["merchant"] == "Imtiaz"
    assert draft["occurred_on"] == yesterday
    assert draft["account_id"] == account["id"]
    assert draft["category_id"] == category["id"]
    assert draft["confidence"] == 0.91


def test_parse_expense_rejects_off_topic() -> None:
    ctx = register_and_login()
    create_account(ctx["headers"])
    res = client.post(
        "/api/v1/ai/parse-expense",
        headers=ctx["headers"],
        json={"text": "Explain quantum mechanics briefly"},
    )
    assert res.status_code == 422, res.text
    assert "transaction" in res.json()["detail"].lower() or "split" in res.json()["detail"].lower()


def test_parse_expense_llm_marks_irrelevant() -> None:
    ctx = register_and_login()
    headers = ctx["headers"]
    create_account(headers)
    # Passes cheap gate via amount-like token, but model rejects as not a txn.
    with patch(
        "app.services.ai_parse.call_ollama",
        return_value='{"relevant":false,"txn_type":"expense","amount":null,'
        '"occurred_on":null,"merchant":null,"note":null,"account_hint":null,'
        '"category_hint":null,"confidence":0,'
        '"rejection_reason":"Not a transaction or split."}',
    ):
        res = client.post(
            "/api/v1/ai/parse-expense",
            headers=headers,
            json={"text": "Chapter 42 about 1905 relativity"},
        )
    assert res.status_code == 422, res.text
    assert "transaction" in res.json()["detail"].lower() or "split" in res.json()["detail"].lower()


def test_parse_expense_rejects_empty_text() -> None:
    ctx = register_and_login()
    res = client.post(
        "/api/v1/ai/parse-expense",
        headers=ctx["headers"],
        json={"text": "   "},
    )
    assert res.status_code == 422


def test_parse_expense_requires_account() -> None:
    ctx = register_and_login()
    with patch("app.services.ai_parse.call_ollama", side_effect=ConnectionError("down")):
        res = client.post(
            "/api/v1/ai/parse-expense",
            headers=ctx["headers"],
            json={"text": "lunch 200"},
        )
    assert res.status_code == 400
    assert "account" in res.json()["detail"].lower()


def test_ai_status_endpoint() -> None:
    ctx = register_and_login()
    with patch("app.api.v1.ai.check_llm_reachable", return_value=False):
        res = client.get("/api/v1/ai/status", headers=ctx["headers"])
    assert res.status_code == 200
    body = res.json()
    assert "enabled" in body
    assert body["llm_reachable"] is False
    assert body["fallback_heuristic"] is True
    assert body["model"]


def test_confirm_flow_create_expense_from_draft_fields() -> None:
    """E2E shape: parse → confirm fields → existing create expense."""
    ctx = register_and_login()
    headers = ctx["headers"]
    account = create_account(headers, name="HBL Current", opening="20000.00")
    create_category(headers, name="Utilities")

    with patch("app.services.ai_parse.call_ollama", side_effect=ConnectionError("down")):
        parsed = client.post(
            "/api/v1/ai/parse-expense",
            headers=headers,
            json={"text": "Nayatel 3500 yesterday"},
        )
    assert parsed.status_code == 200
    draft = parsed.json()["draft"]
    assert draft["amount"] == "3500.00"

    created = client.post(
        "/api/v1/transactions/expenses",
        headers=headers,
        json={
            "account_id": draft["account_id"] or account["id"],
            "amount": draft["amount"],
            "occurred_on": draft["occurred_on"],
            "merchant": draft["merchant"],
            "note": draft.get("note"),
            "category_id": draft.get("category_id"),
        },
    )
    assert created.status_code == 201, created.text
    txn = created.json()
    assert txn["merchant"] and "Nayatel" in txn["merchant"]
    assert txn["amount"] == "3500.00"


def test_llm_failure_without_fallback_returns_error() -> None:
    ctx = register_and_login()
    headers = ctx["headers"]
    create_account(headers)

    from app.services.ai_parse import AiParseError

    with (
        patch("app.services.ai_parse.settings.llm_fallback_heuristic", False),
        patch(
            "app.services.ai_parse.call_ollama",
            side_effect=AiParseError("Local LLM unreachable", status_code=503),
        ),
    ):
        res = client.post(
            "/api/v1/ai/parse-expense",
            headers=headers,
            json={"text": "coffee 300"},
        )
    assert res.status_code == 503
    assert "LLM" in res.json()["detail"]