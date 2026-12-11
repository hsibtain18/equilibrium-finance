"""Smart match: category suggestions for a merchant."""

from datetime import date

from tests.helpers import client, create_account, create_category, register_and_login


def _match(headers: dict, merchant: str) -> dict:
    res = client.get("/api/v1/merchants/match", headers=headers, params={"merchant": merchant})
    assert res.status_code == 200, res.text
    return res.json()


def _expense(headers: dict, account_id: str, category_id: str | None, merchant: str) -> None:
    res = client.post(
        "/api/v1/transactions/expenses",
        headers=headers,
        json={
            "account_id": account_id,
            "category_id": category_id,
            "amount": "400.00",
            "occurred_on": date.today().isoformat(),
            "merchant": merchant,
        },
    )
    assert res.status_code == 201, res.text


def test_directory_match_maps_to_users_category() -> None:
    headers = register_and_login()["headers"]
    create_category(headers, name="Food")
    rides = create_category(headers, name="Rides & transport")
    body = _match(headers, "careem")
    assert body["category_id"] == rides["id"]
    assert body["reason"] == "directory"
    assert body["confidence"] == "medium"


def test_unknown_merchant_has_no_match() -> None:
    headers = register_and_login()["headers"]
    create_category(headers, name="Food")
    body = _match(headers, "Bilal's corner shop")
    assert body["category_id"] is None
    assert body["reason"] is None


def test_saved_choice_beats_directory() -> None:
    headers = register_and_login()["headers"]
    account = create_account(headers)
    create_category(headers, name="Transport")
    work = create_category(headers, name="Work travel")
    _expense(headers, account["id"], work["id"], "Careem")

    body = _match(headers, "CAREEM")
    assert body["category_id"] == work["id"]
    assert body["reason"] == "memory"
    assert body["confidence"] == "high"


def test_latest_choice_is_remembered() -> None:
    headers = register_and_login()["headers"]
    account = create_account(headers)
    food = create_category(headers, name="Food")
    treats = create_category(headers, name="Treats")
    _expense(headers, account["id"], food["id"], "Corner Cafe")
    _expense(headers, account["id"], treats["id"], "corner cafe")

    assert _match(headers, "Corner Cafe")["category_id"] == treats["id"]
