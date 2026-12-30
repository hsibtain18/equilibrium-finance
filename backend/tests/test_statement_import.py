from __future__ import annotations

import json
from decimal import Decimal
from uuid import uuid4

import pytest

from app.services import throttle
from app.services.statement_files import open_statement
from app.services.statement_parser import parse_statement
from app.services.statement_text import parse_amount, readable_name, safe_note
from tests import statement_samples as samples
from tests.helpers import client, create_account, create_category, register_and_login

URL = "/api/v1/imports"


@pytest.fixture(autouse=True)
def _fresh_limits():
    throttle.reset_for_tests()


def parse(data: bytes, name: str = "s.pdf", *, card: bool = False, password: str | None = None, **more):
    return parse_statement(open_statement(data, name, password), credit_card=card, country="PK", **more)


def read(headers: dict, account: dict, data: bytes, name: str = "s.pdf", **form):
    return client.post(
        f"{URL}/read", headers=headers, files={"file": (name, data)}, data={"account_id": account["id"], **form}
    )


def balance_of(headers: dict, account: dict) -> Decimal:
    rows = client.get("/api/v1/accounts", headers=headers).json()
    return next(Decimal(str(a["balance"])) for a in rows if a["id"] == account["id"])


def save_body(account: dict, preview: dict, **more) -> dict:
    keep = ("occurred_on", "description", "merchant", "amount", "direction", "is_transfer", "other_account_id",
            "category_id", "new_category")
    return {
        "client_key": uuid4().hex,
        "account_id": account["id"],
        "file_name": "nov.pdf",
        "rows": [{k: r[k] for k in keep} for r in preview["rows"]],
        **more,
    }


# --- Reading different layouts ----------------------------------------------


@pytest.mark.parametrize(
    ("data", "name"),
    [
        (samples.ruled_pdf(), "s.pdf"),
        (samples.excel(), "s.xlsx"),
        (samples.web_page_xls(), "s.xls"),
        ("\n".join(";".join(f'"{c}"' for c in r) for r in [samples.HEAD, *samples.BANK]).encode("utf-16"), "s.csv"),
    ],
    ids=["pdf", "xlsx", "html-xls", "csv"],
)
def test_same_statement_in_every_format(data: bytes, name: str) -> None:
    found = parse(data, name)
    assert [(e.occurred_on.isoformat(), e.direction, str(e.amount)) for e in found.entries] == [
        ("2026-11-01", "in", "185000.00"),
        ("2026-11-03", "out", "1850.00"),
        ("2026-11-04", "out", "6000.00"),
        ("2026-11-05", "out", "20000.00"),
        ("2026-11-07", "out", "15000.00"),
        ("2026-11-09", "out", "150.00"),
    ]
    assert found.balance_checked and found.closing_balance == Decimal("192000.00")


def test_pdf_without_lines_joins_wrapped_text_and_skips_footers() -> None:
    found = parse(samples.plain_pdf())
    assert len(found.entries) == 24
    assert found.balance_checked
    assert sum(e.direction == "in" for e in found.entries) == 4
    assert found.entries[0].description == "POS KFC DHA BRANCH 1 Karachi Pakistan"
    assert not any("computer" in e.description or "Page" in e.description for e in found.entries)


def test_card_pdf_works_out_the_year_and_direction() -> None:
    found = parse(samples.card_pdf(), card=True)
    assert [(e.occurred_on.isoformat(), e.direction, str(e.amount)) for e in found.entries] == [
        ("2025-12-12", "out", "2450.00"),
        ("2025-12-18", "out", "7500.00"),
        ("2025-12-22", "in", "25000.00"),
        ("2026-01-02", "out", "3199.00"),
    ]
    assert found.entries[0].description == "KFC JOHAR TOWN LAHORE"


def test_card_pdf_with_rows_printed_over_themselves() -> None:
    found = parse(samples.stacked_card_pdf(), card=True)
    assert [(e.occurred_on.isoformat(), e.direction, str(e.amount)) for e in found.entries] == [
        ("2026-10-10", "out", "420.00"),
        ("2026-10-11", "out", "1750.00"),
        ("2026-10-20", "out", "1131.20"),  # the rupee column, not the foreign one
        ("2026-10-21", "out", "8.00"),
        ("2026-11-02", "in", "8000.00"),
        ("2026-11-08", "out", "4000.00"),
    ]
    assert found.entries[0].description == "KFC, KARACHI"
    assert found.entries[-1].description == "AL FATAH STORE, KARACHI"  # the subtotal line isn't part of it
    assert found.totals_match is True and found.closing_balance == Decimal("-9309.20")


def test_a_row_that_was_not_read_shows_up_in_the_totals() -> None:
    found = parse(samples.stacked_card_pdf(leave_out=1), card=True)
    assert found.totals_match is False and found.closing_balance is None


def test_card_statement_names_the_payment_fees_and_shops() -> None:
    headers = register_and_login()["headers"]
    bank = create_account(headers, name="HBL", account_type="bank", opening="50000.00")
    card = create_account(headers, name="Card", account_type="credit", opening="0.00")
    preview = read(headers, card, samples.stacked_card_pdf()).json()
    assert preview["totals_match"] is True
    rows = {r["merchant"]: r for r in preview["rows"]}
    assert rows["Card payment"]["is_transfer"] and rows["Card payment"]["other_account_id"] == bank["id"]
    assert rows["KFC"]["new_category"] == "Food"
    assert rows["Al Madina Service Station"]["new_category"] == "Fuel"
    assert rows["Netflix"]["new_category"] == "Entertainment"
    assert rows["FED on Foreign Transaction Fee"]["new_category"] == "Bank charges"


def test_balance_decides_direction_when_nothing_else_does() -> None:
    text = "Date,Details,Amount,Balance\n13/11/2026,A,100.00,900.00\n14/11/2026,B,50.00,950.00\n15/11/2026,C,20.00,930.00\n"
    found = parse(text.encode(), "s.csv")
    assert [e.direction for e in found.entries][1:] == ["in", "out"]


def test_newest_first_and_a_wrong_row_is_reported() -> None:
    good = "Date,Details,Debit,Credit,Balance\n15/11/2026,C,20,,930\n14/11/2026,B,,50,950\n13/11/2026,A,100,,900\n"
    found = parse(good.encode(), "s.csv")
    assert found.balance_checked and found.closing_balance == Decimal("930")
    assert [e.description for e in found.entries] == ["A", "B", "C"]
    bad = parse(good.replace("950", "951").encode(), "s.csv")
    assert not bad.balance_checked and bad.balance_errors


def test_amounts_names_and_notes() -> None:
    assert readable_name("Canva*P1234567890, CANVA.COM USD Amount: 12.00 USD Conversion Rate: 280.0") == "Canva"
    assert parse_amount("(1,250.50)") == (Decimal("-1250.50"), None)
    assert parse_amount("500.00-") == (Decimal("-500.00"), None)
    assert parse_amount("Rs. 500/-") == (Decimal("500.00"), None)
    assert parse_amount("1,00,000.00 CR") == (Decimal("100000.00"), "in")
    assert parse_amount("KFC") is None
    assert readable_name("POS PURCHASE 4521XXXXXXXX9981 HAJI KARIM BROAST LAHORE PK") == "Haji Karim Broast"
    assert readable_name("IBFT TO AHMED RAZA PK36MEZN0001230101234567") == "Ahmed Raza"
    assert safe_note("IBFT TO AHMED PK36MEZN0001230101234567") == "IBFT TO AHMED •4567"
    assert safe_note("POS 4521XXXXXXXX9981 KFC 13-11-2026") == "POS •9981 KFC 13-11-2026"


# --- Locked and unreadable files --------------------------------------------


@pytest.mark.parametrize(
    ("data", "name"), [(samples.ruled_pdf("s3cret"), "s.pdf"), (samples.excel("s3cret"), "s.xlsx")], ids=["pdf", "xlsx"]
)
def test_locked_file_asks_for_its_password(data: bytes, name: str) -> None:
    headers = register_and_login()["headers"]
    account = create_account(headers, name="HBL", account_type="bank")
    locked = read(headers, account, data, name)
    assert locked.status_code == 423 and "locked" in locked.json()["detail"]
    wrong = read(headers, account, data, name, password="nope")
    assert wrong.status_code == 423 and wrong.json()["detail"] != locked.json()["detail"]
    opened = read(headers, account, data, name, password="s3cret")
    assert opened.status_code == 200, opened.text
    assert len(opened.json()["rows"]) == 6


def test_files_that_cannot_be_read() -> None:
    headers = register_and_login()["headers"]
    account = create_account(headers)
    assert "scan" in read(headers, account, samples.scanned_pdf()).json()["detail"]
    assert read(headers, account, b"\x89PNG....", "photo.png").status_code == 422
    assert read(headers, account, b"%PDF-1.7 broken").status_code == 422
    assert read(headers, account, b"").status_code == 422
    other = register_and_login()["headers"]
    assert read(other, account, samples.ruled_pdf()).status_code == 404


def test_unknown_columns_are_asked_once_then_remembered() -> None:
    headers = register_and_login()["headers"]
    account = create_account(headers)
    data = "Tareekh,Tafseel,Raqam\n13/11/2026,KFC,-500.00\n14/11/2026,Salary,900.00\n".encode()
    first = read(headers, account, data, "s.csv").json()
    assert first["rows"] == [] and [c["title"] for c in first["columns"]] == ["Tareekh", "Tafseel", "Raqam"]
    columns = json.dumps({"date": 0, "description": 1, "amount": 2})
    told = read(headers, account, data, "s.csv", columns=columns).json()
    assert [r["direction"] for r in told["rows"]] == ["out", "in"]
    again = read(headers, account, data, "s.csv").json()
    assert len(again["rows"]) == 2
    assert read(headers, account, data, "s.csv", columns="[1]").status_code == 422


# --- Suggestions, saving and undo -------------------------------------------


def test_suggests_merchants_and_categories() -> None:
    headers = register_and_login()["headers"]
    account = create_account(headers, name="HBL", account_type="bank")
    food = create_category(headers, name="Food & dining")
    rows = read(headers, account, samples.ruled_pdf()).json()["rows"]
    assert [r["merchant"] for r in rows][1:4] == ["KFC", "Al Madina Service Station", "Cash withdrawal"]
    assert rows[0]["new_category"] == "Salary"
    assert rows[1]["category_id"] == food["id"]
    assert [r["new_category"] for r in rows][2:] == ["Fuel", "Cash", None, "Bank charges"]


def test_save_shows_totals_then_marks_duplicates_and_undoes() -> None:
    headers = register_and_login()["headers"]
    account = create_account(headers, name="HBL", account_type="bank", opening="1000.00")
    preview = read(headers, account, samples.ruled_pdf()).json()
    body = save_body(account, preview, balance="statement", closing_balance=preview["closing_balance"])
    saved = client.post(URL, headers=headers, json=body)
    assert saved.status_code == 201, saved.text
    result = saved.json()
    assert (result["saved"], result["date_from"], result["date_to"]) == (6, "2026-11-01", "2026-11-09")
    assert Decimal(result["money_in"]) == 185000 and Decimal(result["money_out"]) == 43000
    assert balance_of(headers, account) == Decimal("192000.00")
    names = {c["name"] for c in client.get("/api/v1/categories", headers=headers).json()}
    assert {"Fuel", "Salary", "Bank charges"} <= names

    # A resend saves nothing new, and reading the file again flags every row.
    assert client.post(URL, headers=headers, json=body).json()["id"] == result["id"]
    assert len(client.get("/api/v1/transactions", headers=headers).json()) == 6
    assert all(r["duplicate"] for r in read(headers, account, samples.ruled_pdf()).json()["rows"])

    assert client.get(URL, headers=headers).json()[0]["id"] == result["id"]
    undone = client.delete(f"{URL}/{result['id']}", headers=headers)
    assert undone.json() == {"removed": 6, "kept": 0}
    assert balance_of(headers, account) == Decimal("1000.00")
    assert client.get("/api/v1/transactions", headers=headers).json() == []
    assert client.delete(f"{URL}/{result['id']}", headers=headers).status_code == 404


@pytest.mark.parametrize(("mode", "expected"), [("keep", "1000.00"), ("add", "143000.00")])
def test_balance_choices(mode: str, expected: str) -> None:
    headers = register_and_login()["headers"]
    account = create_account(headers, opening="1000.00")
    preview = read(headers, account, samples.ruled_pdf()).json()
    saved = client.post(URL, headers=headers, json=save_body(account, preview, balance=mode)).json()
    assert balance_of(headers, account) == Decimal(expected)
    client.delete(f"{URL}/{saved['id']}", headers=headers)
    assert balance_of(headers, account) == Decimal("1000.00")


def test_card_bill_is_a_transfer_not_income() -> None:
    headers = register_and_login()["headers"]
    bank = create_account(headers, name="HBL", account_type="bank", opening="50000.00")
    card = create_account(headers, name="Visa", account_type="credit", opening="0.00")
    preview = read(headers, card, samples.card_pdf()).json()
    bill = next(r for r in preview["rows"] if r["direction"] == "in")
    assert bill["is_transfer"] and bill["other_account_id"] == bank["id"]
    saved = client.post(URL, headers=headers, json=save_body(card, preview, balance="add")).json()
    assert balance_of(headers, bank) == Decimal("25000.00")
    assert balance_of(headers, card) == Decimal("11851.00")
    # The same bill on the bank's own statement is recognised as already saved.
    text = b"Date,Details,Debit,Credit\n24/12/2025,CREDIT CARD PAYMENT,25000.00,\n"
    [row] = read(headers, bank, text, "s.csv").json()["rows"]
    assert row["is_transfer"] and row["duplicate"]
    client.delete(f"{URL}/{saved['id']}", headers=headers)
    assert balance_of(headers, bank) == Decimal("50000.00") and balance_of(headers, card) == 0


@pytest.mark.parametrize("mode", ["keep", "statement"])
def test_only_adding_moves_the_other_account(mode: str) -> None:
    headers = register_and_login()["headers"]
    bank = create_account(headers, name="HBL", account_type="bank", opening="50000.00")
    card = create_account(headers, name="Card", account_type="credit", opening="0.00")
    preview = read(headers, card, samples.stacked_card_pdf()).json()
    saved = client.post(URL, headers=headers, json=save_body(card, preview, balance=mode, closing_balance=preview["closing_balance"])).json()
    assert balance_of(headers, bank) == Decimal("50000.00")  # the payment is already in the bank balance
    assert balance_of(headers, card) == (Decimal("-9309.20") if mode == "statement" else 0)
    client.delete(f"{URL}/{saved['id']}", headers=headers)
    assert balance_of(headers, bank) == Decimal("50000.00") and balance_of(headers, card) == 0


def test_rejects_other_peoples_accounts_and_missing_transfer_account() -> None:
    headers = register_and_login()["headers"]
    mine = create_account(headers)
    theirs = create_account(register_and_login()["headers"])
    row = {"occurred_on": "2026-11-01", "amount": "5.00", "direction": "out", "is_transfer": True}
    base = {"client_key": uuid4().hex, "account_id": mine["id"]}
    assert client.post(URL, headers=headers, json={**base, "rows": [row]}).status_code == 422
    row["other_account_id"] = theirs["id"]
    assert client.post(URL, headers=headers, json={**base, "rows": [row]}).status_code == 422
    assert client.post(URL, headers=headers, json={**base, "account_id": theirs["id"], "rows": [row]}).status_code == 404


def test_clearing_data_removes_imports() -> None:
    ctx = register_and_login()
    headers = ctx["headers"]
    account = create_account(headers)
    preview = read(headers, account, samples.ruled_pdf()).json()
    client.post(URL, headers=headers, json=save_body(account, preview))
    cleared = client.post("/api/v1/me/clear-data", headers=headers, json={"password": ctx["password"]})
    assert cleared.status_code == 204, cleared.text
    assert client.get(URL, headers=headers).json() == []
