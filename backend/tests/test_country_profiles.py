"""One profile, one country, one currency: sign-up country, sample packs and country-only merchants."""

from datetime import date

from app.services.ai_samples import render_samples
from app.services.sample_packs import PACKS
from app.services.merchant_directory import DIRECTORY
from tests.helpers import client, create_account, register_and_login

COUNTRIES = {"PK": "PKR", "AE": "AED", "US": "USD"}


def _search(headers: dict, q: str) -> list[str]:
    res = client.get("/api/v1/merchants/search", headers=headers, params={"q": q})
    assert res.status_code == 200, res.text
    return [row["name"] for row in res.json()]


def test_sign_up_binds_the_profile_to_a_country_and_its_currency() -> None:
    for code, currency in COUNTRIES.items():
        auth = register_and_login(country_code=code)
        me = client.get("/api/v1/auth/me", headers=auth["headers"]).json()
        assert me["country_code"] == code
        assert me["currency_code"] == currency

    default = register_and_login()
    me = client.get("/api/v1/auth/me", headers=default["headers"]).json()
    assert (me["country_code"], me["currency_code"]) == ("PK", "PKR")


def test_unsupported_country_is_refused_at_sign_up() -> None:
    res = client.post(
        "/api/v1/auth/register",
        json={"email": "nowhere@example.com", "password": "CorrectHorseBattery!", "country_code": "GB"},
    )
    assert res.status_code == 422


def test_countries_list_is_public() -> None:
    res = client.get("/api/v1/auth/countries")
    assert res.status_code == 200
    assert {row["code"]: row["currency"] for row in res.json()} == COUNTRIES


def test_everything_a_profile_creates_uses_its_one_currency() -> None:
    headers = register_and_login(country_code="AE")["headers"]
    account = create_account(headers, name="Emirates NBD")
    assert account["currency_code"] == "AED"

    other = client.post(
        "/api/v1/accounts",
        headers=headers,
        json={"name": "Dollar account", "account_type": "bank", "currency_code": "USD"},
    )
    assert other.status_code == 400
    assert "AED" in other.json()["detail"]

    expense = client.post(
        "/api/v1/transactions/expenses",
        headers=headers,
        json={"account_id": account["id"], "amount": "45.00", "occurred_on": date.today().isoformat()},
    )
    assert expense.status_code == 201, expense.text
    assert expense.json()["currency_code"] == "AED"
    assert client.get("/api/v1/home/summary", headers=headers).json()["currency_code"] == "AED"

    person = client.post("/api/v1/people", headers=headers, json={"display_name": "Layla"})
    assert person.status_code in (200, 201), person.text
    iou = client.post(
        "/api/v1/ious",
        headers=headers,
        json={"person_id": person.json()["id"], "direction": "they_owe", "amount": "30.00"},
    )
    assert iou.status_code in (200, 201), iou.text
    assert iou.json()["currency_code"] == "AED"


def test_country_can_change_only_while_the_ledger_is_empty() -> None:
    headers = register_and_login(country_code="PK")["headers"]
    moved = client.put("/api/v1/auth/me/country", headers=headers, json={"country_code": "US"})
    assert moved.status_code == 200, moved.text
    assert moved.json()["currency_code"] == "USD"

    account = create_account(headers, name="Chase")
    assert account["currency_code"] == "USD"

    locked = client.put("/api/v1/auth/me/country", headers=headers, json={"country_code": "AE"})
    assert locked.status_code == 409
    assert "USD" in locked.json()["detail"]

    client.post("/api/v1/onboarding/reset-first-login", headers=headers)
    again = client.put("/api/v1/auth/me/country", headers=headers, json={"country_code": "AE"})
    assert again.status_code == 200
    assert again.json()["currency_code"] == "AED"


def test_each_country_gets_its_own_sample_data_in_its_own_currency() -> None:
    for code, currency in COUNTRIES.items():
        headers = register_and_login(country_code=code)["headers"]
        res = client.post("/api/v1/onboarding/sample-data/populate", headers=headers, json={})
        assert res.status_code == 200, res.text
        assert res.json()["sample_country_code"] == code

        home = client.get("/api/v1/home/summary", headers=headers).json()
        assert home["currency_code"] == currency
        assert len(home["accounts"]) == 5
        assert {a["currency_code"] for a in home["accounts"]} == {currency}
        assert {t["currency_code"] for t in home["recent_transactions"]} == {currency}

        txns = client.get("/api/v1/transactions", headers=headers, params={"limit": 100})
        if txns.status_code == 200:
            rows = txns.json() if isinstance(txns.json(), list) else txns.json().get("items", [])
            assert {t["currency_code"] for t in rows} <= {currency}

        cleared = client.post("/api/v1/onboarding/sample-data/clear", headers=headers)
        assert cleared.status_code == 200
        assert cleared.json()["sample_data_active"] is False


def test_another_countrys_sample_pack_is_refused() -> None:
    headers = register_and_login(country_code="AE")["headers"]
    res = client.post("/api/v1/onboarding/sample-data/populate", headers=headers, json={"country_code": "PK"})
    assert res.status_code == 400
    assert "AED" in res.json()["detail"]


def test_directory_merchants_belong_to_their_country_and_are_not_sample_data() -> None:
    pk = register_and_login(country_code="PK")["headers"]
    ae = register_and_login(country_code="AE")["headers"]
    us = register_and_login(country_code="US")["headers"]

    assert "K-Electric" in _search(pk, "k-elec")
    assert "K-Electric" not in _search(ae, "k-elec")
    assert "K-Electric" not in _search(us, "k-elec")

    assert "DEWA" in _search(ae, "dewa")
    assert "DEWA" not in _search(pk, "dewa")
    assert "Con Edison" in _search(us, "con ed")
    assert "Con Edison" not in _search(ae, "con ed")

    # Worldwide brands are everywhere.
    for headers in (pk, ae, us):
        assert "Uber" in _search(headers, "uber")

    # Loading and clearing a sample pack leaves the permanent list alone.
    client.post("/api/v1/onboarding/sample-data/populate", headers=pk, json={})
    client.post("/api/v1/onboarding/sample-data/clear", headers=pk)
    assert "K-Electric" in _search(pk, "k-elec")


def test_directory_has_country_lists_without_duplicate_names() -> None:
    names = [m.name.lower() for m in DIRECTORY]
    assert len(names) == len(set(names))
    for code in COUNTRIES:
        assert sum(1 for m in DIRECTORY if m.available_in(code)) > 60
    assert not any(m.available_in("AE") for m in DIRECTORY if m.name == "K-Electric")


def test_ai_samples_use_local_names_and_amounts() -> None:
    pk = {s.id: s for s in render_samples([], None, country="PK")}
    ae = {s.id: s for s in render_samples([], None, country="AE")}
    us = {s.id: s for s in render_samples([], None, country="US")}
    assert pk["restaurant-split"].text == "restaurant 5000, I paid, split with Ali and Rehman"
    assert ae["restaurant-split"].text == "restaurant 150, I paid, split with Omar and Layla"
    assert us["restaurant-split"].text == "restaurant 50, I paid, split with Jake and Emily"
    assert "Skardu" in pk["trip"].text and "Hatta" in ae["trip"].text and "Lake Tahoe" in us["trip"].text
    assert "Khaadi" not in ae["question-month"].text and "Khaadi" not in us["question-month"].text
    assert "AED" in ae["paid-by-friend"].note and "$" in us["paid-by-friend"].note and "Rs" in pk["paid-by-friend"].note


def test_sample_data_covers_a_month_and_stays_within_income() -> None:
    for code, pack in PACKS.items():
        expenses = [row for row in pack.transactions if row[0] == "expense"]
        assert {row[4] for row in expenses} >= {0, 27}, code
        assert max(row[4] for row in pack.transactions) <= 29, code
        assert len(expenses) >= 40, code
        income = sum(row[3] for row in pack.transactions if row[0] == "income")
        spent = sum(row[3] for row in expenses) + sum(bill.total for bill in pack.bills)
        assert spent < income, code
        for category, limit in pack.budgets:
            used = sum(row[3] for row in expenses if row[2] == category)
            used += sum(bill.total for bill in pack.bills if bill.category == category)
            assert used < limit, (code, category, used)

