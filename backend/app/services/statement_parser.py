"""Turns statement rows into transactions, whatever order or titles the bank uses.

Where the statement prints a running balance, it is used to prove the reading: every entry has to
move the balance by exactly its own amount. That also settles which way the money went when the
statement doesn't say.
"""

from __future__ import annotations

import hashlib
import re
from collections import Counter
from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import Decimal

from app.services.statement_files import Sheet
from app.services.statement_text import (
    CLOSING,
    MONEY_IN,
    NOT_AN_ENTRY,
    OPENING,
    find_header,
    numeric_parts,
    parse_amount,
    parse_date,
    roles_of,
    statement_end,
)

ROLES = ("date", "description", "debit", "credit", "amount", "balance", "kind")
MAX_ENTRIES = 5000


@dataclass
class Entry:
    occurred_on: date
    description: str
    amount: Decimal  # always positive once finished
    direction: str | None  # "in" | "out"
    balance: Decimal | None = None
    unsure: bool = False


@dataclass
class Statement:
    entries: list[Entry] = field(default_factory=list)
    closing_balance: Decimal | None = None
    balance_checked: bool = False
    balance_errors: int = 0
    # Opening + money in and out = closing. None when the statement doesn't print both.
    totals_match: bool | None = None
    dates_unclear: bool = False
    day_first: bool = True
    # Filled when the columns couldn't be worked out, so the person can point at them.
    columns: list[tuple[str, list[str]]] = field(default_factory=list)
    layout: str = ""


def layout_key(titles: list[str]) -> str:
    """The same for every statement with these column titles, so one answer is enough."""
    return hashlib.sha256("|".join(" ".join(t.lower().split()) for t in titles).encode()).hexdigest()[:40]


def table_titles(sheet: Sheet) -> tuple[int, list[str]]:
    """Where the table starts and its titles. -1 when the file has no title row."""
    found = find_header(sheet.rows)
    if found:
        return found[0], sheet.rows[found[0]]
    # The widest common row shape; its first row without any amount or date is taken as the titles.
    sizes = Counter(sum(1 for c in row if c) for row in sheet.rows if sum(1 for c in row if c) >= 3)
    if not sizes:
        return -1, []
    size = max(sizes, key=lambda s: (sizes[s], s))
    for at, row in enumerate(sheet.rows):
        filled = [c for c in row if c]
        if len(filled) >= size:
            words = not any(parse_amount(c) or numeric_parts(c) for c in filled)
            return (at, row) if words else (at - 1, [""] * len(row))
    return -1, []


def parse_statement(
    sheet: Sheet,
    *,
    credit_card: bool,
    country: str | None = None,
    columns: dict[str, int] | None = None,
    day_first: bool | None = None,
) -> Statement:
    start, titles = table_titles(sheet)
    result = Statement(layout=layout_key(titles))
    roles = columns or roles_of(titles)
    body = sheet.rows[start + 1 :]
    if "date" not in roles or not roles.keys() & {"debit", "credit", "amount"}:
        result.columns = _describe(titles, body)
        return result

    dates = [_cell(row, roles, "date") for row in body]
    result.day_first, result.dates_unclear = _date_order(dates, country)
    if day_first is not None:
        result.day_first, result.dates_unclear = day_first, False

    entries, opening, closing = _collect(body, titles, roles, result.day_first, statement_end(sheet.text))
    if not entries:
        result.columns = _describe(titles, body)
        return result
    # Some print these above or below the table rather than in it.
    opening = _printed(OPENING, sheet.text) if opening is None else opening
    closing = _printed(CLOSING, sheet.text) if closing is None else closing
    _directions(entries, credit_card=credit_card)
    _check_balance(result, entries, opening, closing)
    for entry in entries:
        if entry.direction is None:
            entry.direction = "in" if MONEY_IN.search(entry.description) else "out"
            entry.unsure = not credit_card
    if sum(e.balance is not None for e in entries) < 2:
        _check_totals(result, entries, opening, closing, credit_card=credit_card)
    result.entries = sorted(entries, key=lambda e: e.occurred_on)
    return result


def _printed(label: re.Pattern[str], text: str) -> Decimal | None:
    """"Current Balance: PKR 12,345.67" -> 12345.67"""
    found = re.search(label.pattern + r"[\s:]*(?:[A-Z]{3}|Rs\.?)?[ \t]*(-?[\d,]+\.\d{2})\b", text)
    return Decimal(found[1].replace(",", "")) if found else None


def _describe(titles: list[str], body: list[list[str]]) -> list[tuple[str, list[str]]]:
    width = max([len(titles), *(len(row) for row in body[:50])], default=0)
    out = []
    for i in range(min(width, 20)):
        samples = [row[i] for row in body if len(row) > i and row[i]][:3]
        out.append((titles[i] if i < len(titles) else "", samples))
    return out if any(samples for _, samples in out) else []


def _cell(row: list[str], roles: dict[str, int], role: str) -> str:
    i = roles.get(role)
    return row[i].strip() if i is not None and i < len(row) else ""


def _date_order(cells: list[str], country: str | None) -> tuple[bool, bool]:
    """(day first?, unclear?) for dates like 03/04/2026."""
    parts = [p for c in cells if (p := numeric_parts(c))]
    if any(a > 12 for a, _ in parts):
        return True, False
    if any(b > 12 for _, b in parts):
        return False, False
    usual = country != "US"
    if not parts or all(a == b for a, b in parts):
        return usual, False

    def disorder(day_first: bool) -> int:
        days = [d[0] for c in cells if (d := parse_date(c, day_first=day_first, until=None))]
        steps = list(zip(days, days[1:]))
        wrong_way = min(sum(a > b for a, b in steps), sum(a < b for a, b in steps))
        return wrong_way + sum(d > date.today() + timedelta(days=2) for d in days)

    as_day, as_month = disorder(True), disorder(False)
    if as_day == as_month:
        return usual, True
    return as_day < as_month, False


def _collect(
    body: list[list[str]], titles: list[str], roles: dict[str, int], day_first: bool, until: date | None
) -> tuple[list[Entry], Decimal | None, Decimal | None]:
    entries: list[Entry] = []
    opening = closing = None
    waiting: tuple[date, str] | None = None  # a dated line whose amount is printed on the next line
    open_entry: Entry | None = None  # the entry that following lines without a date still belong to
    extra_lines = 0
    text_columns = [
        i for i, title in enumerate(titles) if roles.get("description") is None and i not in roles.values()
    ]
    for row in body:
        if not any(row):
            open_entry = waiting = None
            continue
        if row == titles:
            continue
        words = _cell(row, roles, "description") or " ".join(row[i] for i in text_columns if i < len(row) and row[i])
        when = parse_date(_cell(row, roles, "date"), day_first=day_first, until=until)
        if when:
            # A second date is the posting date; anything after the dates belongs to the description.
            rest = when[1]
            second = parse_date(rest, day_first=day_first, until=until)
            rest = second[1] if second else rest
            words = f"{rest} {words}".strip()
            second = parse_date(words, day_first=day_first, until=until)
            words = second[1] if second and second[1] else words
        else:
            words = f"{_cell(row, roles, 'date')} {words}".strip()

        amount, direction = _amount(row, roles)
        balance = parse_amount(_cell(row, roles, "balance"))
        balance_value = None
        if balance:
            balance_value = -abs(balance[0]) if balance[1] == "out" else balance[0]

        if OPENING.search(words) or CLOSING.search(words):
            value = balance_value if balance_value is not None else amount
            if value is not None:
                if OPENING.search(words):
                    opening = value if opening is None else opening
                else:
                    closing = value
            open_entry = waiting = None
            continue
        if when is None and NOT_AN_ENTRY.search(words):
            open_entry = waiting = None
            continue

        if when is None and waiting and amount:
            when, words = (waiting[0], ""), f"{waiting[1]} {words}".strip()
        if when and amount:
            open_entry = Entry(when[0], words, amount, direction, balance_value)
            entries.append(open_entry)
            waiting, extra_lines = None, 0
            if len(entries) > MAX_ENTRIES:
                break
        elif when:
            waiting, open_entry = (when[0], words), None
        elif waiting and words:
            waiting = (waiting[0], f"{waiting[1]} {words}")
        elif open_entry and words and not amount and extra_lines < 4:
            open_entry.description = f"{open_entry.description} {words}".strip()
            extra_lines += 1
    return entries, opening, closing


def _amount(row: list[str], roles: dict[str, int]) -> tuple[Decimal | None, str | None]:
    """A signed amount and, when the statement says so, which way it went."""
    for role, way, other in (("debit", "out", "in"), ("credit", "in", "out")):
        found = parse_amount(_cell(row, roles, role))
        if found and found[0]:
            # Some banks print debits as negatives in the debit column; that is still money out.
            return abs(found[0]), other if role == "credit" and found[0] < 0 else way
    found = parse_amount(_cell(row, roles, "amount"))
    if not found or not found[0]:
        return None, None
    value, way = found
    kind = _cell(row, roles, "kind").lower().strip(". ")
    if way is None and kind:
        if kind in {"c", "cr"} or kind.startswith(("credit", "deposit")):
            way = "in"
        elif kind in {"d", "dr"} or kind.startswith(("debit", "withdraw", "purchase", "sale")):
            way = "out"
    return (abs(value) if way else value), way


def _directions(entries: list[Entry], *, credit_card: bool) -> None:
    """Use minus signs and CR/DR marks for the entries that don't say which way they went."""
    open_ones = [e for e in entries if e.direction is None]
    marks = {e.direction for e in entries if e.direction}
    negative = sum(e.amount < 0 for e in open_ones)
    if negative:
        # On a card, purchases outnumber payments, whichever sign the bank gives them.
        minus_is_out = not credit_card or negative > len(open_ones) / 2
        for e in open_ones:
            e.direction = "out" if (e.amount < 0) == minus_is_out else "in"
    elif len(marks) == 1:
        # Only the exceptions are marked: "CR" on a card, for example.
        for e in open_ones:
            e.direction = "out" if marks == {"in"} else "in"
    for e in entries:
        e.amount = abs(e.amount)


def _check_totals(
    result: Statement, entries: list[Entry], opening: Decimal | None, closing: Decimal | None, *, credit_card: bool
) -> None:
    """No running balance: the opening and closing figures still show whether every line was read."""
    if opening is None or closing is None:
        return
    moved = sum(e.amount if e.direction == "in" else -e.amount for e in entries)
    result.totals_match = False
    # A card prints what is owed, so spending raises it; the app holds that as a negative balance.
    for sign in (-1, 1) if credit_card else (1, -1):
        if closing == opening + moved * sign:
            result.totals_match = True
            result.closing_balance = closing * sign
            return


def _check_balance(result: Statement, entries: list[Entry], opening: Decimal | None, closing: Decimal | None) -> None:
    if sum(e.balance is not None for e in entries) < 2:
        result.closing_balance = None
        return

    best: tuple[int, int, bool, int, list[str | None]] | None = None
    for newest_first in (False, True):
        ordered = list(reversed(entries)) if newest_first else entries
        for sign in (1, -1):  # -1: a card's balance is what is owed, so spending raises it
            right = wrong = 0
            ways: list[str | None] = []
            before = opening
            pending: list[Entry] = []
            for e in ordered:
                pending.append(e)
                ways.append(e.direction)
                if e.balance is None:
                    continue
                if before is not None:
                    change = (e.balance - before) * sign
                    if len(pending) == 1 and e.direction is None and abs(change) == e.amount:
                        ways[-1] = "in" if change > 0 else "out"
                        right += 1
                    elif all(p.direction for p in pending) and change == sum(
                        p.amount if p.direction == "in" else -p.amount for p in pending
                    ):
                        right += 1
                    else:
                        wrong += 1
                before, pending = e.balance, []
            score = (right, -wrong, not newest_first, sign, ways)
            if best is None or score[:4] > best[:4]:
                best = score
    assert best is not None
    right, wrong, oldest_first, sign, ways = best[0], -best[1], best[2], best[3], best[4]
    if right <= wrong:
        result.balance_errors = wrong
        return
    ordered = entries if oldest_first else list(reversed(entries))
    for e, way in zip(ordered, ways):
        e.direction = way
    last = next(e.balance for e in reversed(ordered) if e.balance is not None)
    result.closing_balance = last * sign
    result.balance_checked = wrong == 0
    result.balance_errors = wrong
