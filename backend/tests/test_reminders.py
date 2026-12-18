"""Reminder wording, WhatsApp grid and the 24-hour cooldown. No database needed."""

from datetime import date
from decimal import Decimal
from uuid import uuid4

from app.main import app
from app.services.reminders import (
    COOLDOWN_SECONDS,
    OpenItem,
    build_preview,
    claim_cooldown,
    reset_reminder_cooldowns_for_tests,
)

ITEMS = [
    OpenItem(date(2026, 12, 2), "Groceries", Decimal("640")),
    OpenItem(date(2026, 12, 8), "KFC", Decimal("850")),
    OpenItem(date(2026, 12, 11), "Petrol", Decimal("1500")),
    OpenItem(date(2026, 12, 14), "Uber", Decimal("320")),
    OpenItem(date(2026, 12, 16), "Dinner", Decimal("1200")),
]


def test_total_count_and_numbered_lines() -> None:
    preview = build_preview("Hassan", "Ali", "PKR", ITEMS)
    assert preview.count == 5
    assert preview.total == Decimal("4510")
    assert preview.lines[0] == "1. 02 Dec · Groceries · PKR 640"
    assert preview.lines[-1] == "Total: PKR 4,510 across 5 bills"
    assert preview.title == "Hassan reminds you: PKR 4,510 open"


def test_single_bill_uses_singular() -> None:
    preview = build_preview("Hassan", "Ali", "PKR", ITEMS[:1])
    assert preview.lines[-1] == "Total: PKR 640 across 1 bill"


def test_whatsapp_text_has_aligned_grid_in_code_block() -> None:
    text = build_preview("Hassan", "Ali", "PKR", ITEMS).text
    lines = text.split("\n")
    start = lines.index("```") + 1
    end = lines.index("```", start)
    grid = lines[start:end]
    # Every row of the table (and the rules) has the same width, so columns line up on a phone.
    assert len({len(line) for line in grid if line.strip()}) == 1
    assert grid[0].split() == ["#", "Date", "What", "Amount"]
    assert grid[-1].strip() == "Total: PKR 4,510"
    assert len(grid[-1]) == len(grid[0])
    assert text.startswith("Hi Ali, here's what is still open between us:")
    assert text.endswith("Please settle when you can. Thanks, Hassan.")


def test_decimal_amounts_keep_cents() -> None:
    items = [OpenItem(date(2026, 12, 1), "Coffee", Decimal("12.5"))]
    preview = build_preview("Hassan", "Ali", "USD", items)
    assert preview.lines[0] == "1. 01 Dec · Coffee · USD 12.50"


def test_long_names_are_cut_in_grid() -> None:
    items = [OpenItem(date(2026, 12, 1), "x" * 60, Decimal("10"))]
    grid_row = build_preview("Hassan", "Ali", "PKR", items).text.split("\n")[5]
    assert "x" * 24 in grid_row
    assert "x" * 25 not in grid_row


def test_cooldown_allows_one_reminder_per_day_per_friend() -> None:
    reset_reminder_cooldowns_for_tests()
    key = (uuid4(), uuid4())
    assert claim_cooldown(key, now=1000.0) is True
    assert claim_cooldown(key, now=1000.0 + COOLDOWN_SECONDS - 1) is False
    assert claim_cooldown(key, now=1000.0 + COOLDOWN_SECONDS + 1) is True


def test_cooldown_is_separate_per_friend() -> None:
    reset_reminder_cooldowns_for_tests()
    sender = uuid4()
    assert claim_cooldown((sender, uuid4()), now=0.0) is True
    assert claim_cooldown((sender, uuid4()), now=0.0) is True


def test_reminder_routes_are_registered() -> None:
    paths = app.openapi()["paths"]
    assert "get" in paths["/api/v1/people/{person_id}/reminder"]
    assert "post" in paths["/api/v1/people/{person_id}/remind"]
