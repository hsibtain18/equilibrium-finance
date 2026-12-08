"""First-login onboarding + Pakistan sample populate/clear."""

from datetime import date

from tests.helpers import client, create_account, register_and_login


def test_first_login_empty_then_populate_and_clear_pk_sample() -> None:
    auth = register_and_login()
    headers = auth["headers"]

    status = client.get("/api/v1/onboarding/status", headers=headers)
    assert status.status_code == 200, status.text
    body = status.json()
    assert body["tutorial_completed"] is False
    assert body["sample_data_active"] is False
    assert body["is_empty"] is True

    done = client.post("/api/v1/onboarding/tutorial/complete", headers=headers)
    assert done.status_code == 200
    assert done.json()["tutorial_completed"] is True

    populated = client.post(
        "/api/v1/onboarding/sample-data/populate",
        headers=headers,
        json={"country_code": "PK"},
    )
    assert populated.status_code == 200, populated.text
    assert populated.json()["sample_data_active"] is True
    assert populated.json()["sample_country_code"] == "PK"
    assert populated.json()["has_accounts"] is True
    assert populated.json()["has_transactions"] is True

    home = client.get("/api/v1/home/summary", headers=headers)
    assert home.status_code == 200
    assert len(home.json()["accounts"]) >= 3
    assert any(a["name"] == "HBL Current" for a in home.json()["accounts"])

    # Mutations are blocked while sample is active
    account_id = home.json()["accounts"][0]["id"]
    blocked = client.post(
        "/api/v1/transactions/expenses",
        headers=headers,
        json={
            "account_id": account_id,
            "amount": "100.00",
            "occurred_on": date.today().isoformat(),
            "note": "Real chai",
        },
    )
    assert blocked.status_code == 409, blocked.text
    assert "Clear sample data first" in blocked.json()["detail"]

    cleared = client.post("/api/v1/onboarding/sample-data/clear", headers=headers)
    assert cleared.status_code == 200
    assert cleared.json()["sample_data_active"] is False

    # After clear, adding works (may need an account again)
    recreate = client.post(
        "/api/v1/onboarding/sample-data/populate",
        headers=headers,
        json={"country_code": "PK"},
    )
    assert recreate.status_code == 200
    client.post("/api/v1/onboarding/sample-data/clear", headers=headers)
    account = create_account(headers, name="Real Cash")
    expense = client.post(
        "/api/v1/transactions/expenses",
        headers=headers,
        json={
            "account_id": account["id"],
            "amount": "100.00",
            "occurred_on": date.today().isoformat(),
            "note": "Real chai",
        },
    )
    assert expense.status_code == 201, expense.text


def test_reset_first_login_wipes_ledger() -> None:
    auth = register_and_login()
    headers = auth["headers"]
    create_account(headers, name="Temp Cash")
    assert client.get("/api/v1/onboarding/status", headers=headers).json()["has_accounts"] is True

    reset = client.post("/api/v1/onboarding/reset-first-login", headers=headers)
    assert reset.status_code == 200
    body = reset.json()
    assert body["is_empty"] is True
    assert body["tutorial_completed"] is False
    assert body["sample_data_active"] is False


def test_unsupported_country_pack() -> None:
    auth = register_and_login()
    res = client.post(
        "/api/v1/onboarding/sample-data/populate",
        headers=auth["headers"],
        json={"country_code": "US"},
    )
    assert res.status_code == 400
