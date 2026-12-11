"""Merchant search: personal history first, verified directory after."""

import json
import uuid
from datetime import date

from app.db.session import SessionLocal
from app.models.merchant_memory import MerchantMemory
from app.models.user import User
from app.services.ai_text import merchant_key
from app.services.merchant_directory import DIRECTORY, load_directory
from app.services.merchants import POPULAR_MIN_USERS, directory_entry
from tests.helpers import client, create_account, register_and_login


def _search(headers: dict, q: str) -> list[dict]:
    res = client.get("/api/v1/merchants/search", headers=headers, params={"q": q})
    assert res.status_code == 200, res.text
    return res.json()


def test_directory_entries_are_unique_and_lookup_by_alias() -> None:
    names = [m.name.lower() for m in DIRECTORY]
    assert len(names) == len(set(names))
    assert directory_entry("k electric").name == "K-Electric"
    assert directory_entry("Food Panda").name == "Foodpanda"
    assert directory_entry("Corner shop") is None


def test_search_returns_verified_directory_matches() -> None:
    headers = register_and_login()["headers"]
    results = _search(headers, "care")
    assert results[0]["name"] == "Careem"
    assert results[0]["verified"] is True
    assert results[0]["source"] == "directory"
    assert results[0]["category_hint"] == "Transport"


def test_history_ranks_first_and_is_not_duplicated() -> None:
    headers = register_and_login()["headers"]
    account = create_account(headers)
    for merchant in ("Careem", "careem", "Cafe Aylanto"):
        res = client.post(
            "/api/v1/transactions/expenses",
            headers=headers,
            json={
                "account_id": account["id"],
                "amount": "300.00",
                "occurred_on": date.today().isoformat(),
                "merchant": merchant,
            },
        )
        assert res.status_code == 201, res.text

    results = _search(headers, "ca")
    names = [r["name"] for r in results]
    assert names.count("Careem") == 1
    careem = next(r for r in results if r["name"] == "Careem")
    assert careem["source"] == "history"
    assert careem["verified"] is True
    assert careem["use_count"] == 2

    aylanto = next(r for r in results if r["name"] == "Cafe Aylanto")
    assert aylanto["verified"] is False
    assert names.index("Cafe Aylanto") < names.index("Carrefour")


def test_history_matches_ignore_punctuation() -> None:
    headers = register_and_login()["headers"]
    account = create_account(headers)
    res = client.post(
        "/api/v1/transactions/expenses",
        headers=headers,
        json={
            "account_id": account["id"],
            "amount": "5400.00",
            "occurred_on": date.today().isoformat(),
            "merchant": "K-Electric",
        },
    )
    assert res.status_code == 201, res.text
    results = _search(headers, "k electric")
    assert results[0]["name"] == "K-Electric"
    assert results[0]["source"] == "history"


def test_extra_directory_file_adds_and_overrides(tmp_path) -> None:
    extra = tmp_path / "extra.json"
    extra.write_text(
        json.dumps(
            [
                {"name": "Zameen Chai", "category": "Food", "aliases": ["zameen"]},
                {"name": "Careem", "category": "Travel"},
            ]
        )
    )
    entries = {m.name: m for m in load_directory(str(extra))}
    assert entries["Zameen Chai"].aliases == ("zameen",)
    assert entries["Careem"].category == "Travel"
    assert "Foodpanda" in entries


def test_merchant_saved_by_many_users_becomes_popular() -> None:
    tag = uuid.uuid4().hex[:8]
    name = f"Chaiwala {tag}"
    key = merchant_key(name)
    db = SessionLocal()
    try:
        users = [User(email=f"pop-{tag}-{i}@example.com") for i in range(POPULAR_MIN_USERS)]
        db.add_all(users)
        db.flush()
        # One short of the threshold: still private.
        for u in users[:-1]:
            db.add(MerchantMemory(user_id=u.id, merchant_key=key, merchant_display=name))
        db.commit()
        headers = register_and_login()["headers"]
        assert all(r["name"] != name for r in _search(headers, f"chaiwala {tag}"))

        db.add(MerchantMemory(user_id=users[-1].id, merchant_key=key, merchant_display=name))
        db.commit()
        hit = next(r for r in _search(headers, f"chaiwala {tag}") if r["name"] == name)
        assert hit["source"] == "popular"
        assert hit["verified"] is False
    finally:
        for u in db.query(User).filter(User.email.like(f"pop-{tag}-%")).all():
            db.delete(u)
        db.commit()
        db.close()


def test_search_requires_query() -> None:
    headers = register_and_login()["headers"]
    res = client.get("/api/v1/merchants/search", headers=headers, params={"q": ""})
    assert res.status_code == 422
