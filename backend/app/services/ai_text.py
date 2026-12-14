"""Pure text helpers for AI parsing (no DB). English + Roman Urdu."""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal, InvalidOperation
from uuid import UUID

_MULTIPLIERS = {
    "k": 1000,
    "hazar": 1000,
    "hazaar": 1000,
    "hzar": 1000,
    "thousand": 1000,
    "lakh": 100_000,
    "lakhs": 100_000,
    "lac": 100_000,
    "lacs": 100_000,
}

_INDIAN_GROUP_RE = re.compile(r"(?<=\d),(?=\d{2},\d)")
_THOUSANDS_RE = re.compile(r"(?<=\d),(?=\d{3}(?!\d))")

_AMOUNT_RE = re.compile(
    r"(?<![\w.])"
    r"(?P<pre>(?:rs\.?|pkr|rupees?|usd|aed|dhs?|dirhams?|\$)\s*)?"
    r"(?P<num>\d+(?:\.\d{1,2})?)"
    r"(?:\s*(?P<mult>k|hazaa?r|hzar|thousand|lakhs?|lacs?)(?![a-z]))?"
    r"(?P<post>\s*(?:rs|rupees?|rupay|rupaye|pkr|usd|aed|dhs?|dirhams?|dollars?|bucks)(?![a-z])|/-)?",
    re.IGNORECASE,
)

_RELATIVE_DATES: list[tuple[re.Pattern[str], int]] = [
    (re.compile(r"\bday before yesterday\b", re.I), -2),
    (re.compile(r"\bparso[n]?\b", re.I), -2),
    (re.compile(r"\byesterday\b", re.I), -1),
    (re.compile(r"\blast night\b", re.I), -1),
    (re.compile(r"\bkal\b", re.I), -1),
    (re.compile(r"\btoday\b", re.I), 0),
    (re.compile(r"\btonight\b", re.I), 0),
    (re.compile(r"\baa?j\b", re.I), 0),
]

_DAYS_AGO_RE = re.compile(r"\b(\d{1,2})\s*(?:days?\s+ago|din\s+pehl[ae]y?)\b", re.I)
_ISO_DATE_RE = re.compile(r"\b(20\d{2})-(\d{1,2})-(\d{1,2})\b")

_MONTHS = {
    "jan": 1, "feb": 2, "mar": 3, "apr": 4, "may": 5, "jun": 6,
    "jul": 7, "aug": 8, "sep": 9, "oct": 10, "nov": 11, "dec": 12,
}
_MONTH_ALT = r"(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*"
_DAY_MONTH_RE = re.compile(r"\b(\d{1,2})(?:st|nd|rd|th)?\s+" + _MONTH_ALT + r"\b", re.I)
_MONTH_DAY_RE = re.compile(r"\b" + _MONTH_ALT + r"\s+(\d{1,2})(?:st|nd|rd|th)?\b", re.I)

_WEEKDAYS = {
    "monday": 0, "peer": 0, "pir": 0,
    "tuesday": 1, "mangal": 1,
    "wednesday": 2, "budh": 2,
    "thursday": 3, "jumeraat": 3, "jumerat": 3,
    "friday": 4, "juma": 4, "jumma": 4,
    "saturday": 5,
    "sunday": 6, "itwar": 6, "itwaar": 6,
}
_WEEKDAY_RE = re.compile(
    r"\b(?:(last|pichl[ae]y?)\s+)?(" + "|".join(_WEEKDAYS) + r")\b",
    re.I,
)

_SEP_RE = re.compile(r"\s*(?:;|\+|\n|,|&|\band\b|\baur\b|\bphir\b|\bthen\b|\bplus\b)\s*", re.I)

CATEGORY_KEYWORDS: dict[str, tuple[str, ...]] = {
    "food": (
        "lunch", "dinner", "breakfast", "nashta", "khana", "chai", "tea", "coffee",
        "restaurant", "burger", "pizza", "biryani", "kfc", "mcdonalds", "foodpanda",
        "cafe", "snacks", "juice", "dhaba", "samosa", "paratha", "shawarma", "karahi",
        "ice cream", "bakery",
    ),
    "transport": (
        "petrol", "fuel", "diesel", "careem", "uber", "indrive", "bykea", "rickshaw",
        "taxi", "bus", "metro", "parking", "toll", "cng",
    ),
    "bills": (
        "nayatel", "ptcl", "internet", "wifi", "bijli", "electricity", "k-electric",
        "kelectric", "lesco", "iesco", "sui", "gas", "water", "bill",
    ),
    "groceries": (
        "imtiaz", "grocery", "groceries", "sabzi", "vegetables", "fruit", "milk",
        "doodh", "carrefour", "naheed", "alfatah",
    ),
    "shopping": ("daraz", "clothes", "kapray", "shoes", "shopping", "mall", "outfitters"),
    "health": ("doctor", "medicine", "dawai", "pharmacy", "hospital", "lab"),
    "rent": ("rent", "kiraya"),
    "salary": ("salary", "tankhwa", "tankhwah"),
}

CATEGORY_ALIASES: dict[str, tuple[str, ...]] = {
    "food": ("food", "dining", "eating", "restaurant", "meal"),
    "transport": ("transport", "travel", "fuel", "commute"),
    "bills": ("bill", "utilit"),
    "groceries": ("grocer",),
    "shopping": ("shopping",),
    "health": ("health", "medical", "medicine"),
    "rent": ("rent", "housing"),
    "salary": ("salary", "wage"),
}

STOPWORDS = frozenset(
    """
    rs pkr usd aed dhs dirham dirhams dollar dollars bucks rupee rupees spent spend paid pay payment for at on of a an the from to via using with by
    my me i in into split splitted share shared equally evenly between and transfer transferred moved
    move sent owes owe lent borrowed received recieved got bought purchase buy expense income it was
    is we us each ways half today yesterday tonight night last day before ago days this that
    ka ki ke ko se pe par mein main may liye kharcha kharch diye diya kiya kiye hain hai ho mujhe
    maine mene ne sath saath wala wali rupay rupaye dene dena lene lena udhaar udhar baant banta mila
    mili aaye aaya bheje bheja daale daala dala dali dalwaya liya liye li lia diye dia kia hua hue
    k aur phir aaj aj kal parso parson din pehle pehlay
    """.split()
)

_TOKEN_RE = re.compile(r"[A-Za-z][A-Za-z'\-]*|\d+(?:\.\d+)?|,")


@dataclass(frozen=True)
class AmountMatch:
    value: Decimal
    start: int
    end: int
    has_currency: bool


@dataclass(frozen=True)
class Mention:
    id: UUID
    name: str
    start: int
    end: int


def normalize_text(text: str) -> str:
    lines = (" ".join(line.split()) for line in text.strip().splitlines())
    cleaned = "\n".join(line for line in lines if line)
    cleaned = _INDIAN_GROUP_RE.sub("", cleaned)
    return _THOUSANDS_RE.sub("", cleaned)


def to_amount(raw: object) -> Decimal | None:
    try:
        value = Decimal(str(raw).replace(",", ""))
    except (InvalidOperation, ValueError):
        return None
    if value <= 0:
        return None
    return value.quantize(Decimal("0.01"))


def find_amounts(text: str) -> list[AmountMatch]:
    found: list[AmountMatch] = []
    for match in _AMOUNT_RE.finditer(text):
        mult = (match.group("mult") or "").lower()
        has_currency = bool(match.group("pre") or match.group("post"))
        end = match.end()
        if not mult and not match.group("post") and end < len(text) and text[end].isalpha():
            continue  # "3pm", "2nd", "4g"
        value = to_amount(match.group("num"))
        if value is None:
            continue
        if mult:
            value = (value * _MULTIPLIERS.get(mult, _MULTIPLIERS.get(mult.rstrip("s"), 1))).quantize(
                Decimal("0.01")
            )
        found.append(AmountMatch(value=value, start=match.start(), end=end, has_currency=has_currency))
    return found


def pick_amount(amounts: list[AmountMatch]) -> AmountMatch | None:
    if not amounts:
        return None
    with_currency = [a for a in amounts if a.has_currency]
    pool = with_currency or amounts
    return max(pool, key=lambda a: a.value)


def _resolve_month_day(day: int, month: int, today: date) -> date | None:
    try:
        candidate = date(today.year, month, day)
    except ValueError:
        return None
    if candidate > today:
        try:
            candidate = date(today.year - 1, month, day)
        except ValueError:
            return None
    return candidate


def find_date(text: str, today: date) -> tuple[date | None, list[tuple[int, int]]]:
    """Return the first explicit date in text plus every date-like span (to blank before amounts)."""
    spans: list[tuple[int, int]] = []
    resolved: date | None = None

    def keep(value: date | None, span: tuple[int, int]) -> None:
        nonlocal resolved
        spans.append(span)
        if resolved is None and value is not None:
            resolved = value

    for m in _ISO_DATE_RE.finditer(text):
        try:
            keep(date(int(m.group(1)), int(m.group(2)), int(m.group(3))), m.span())
        except ValueError:
            spans.append(m.span())
    for m in _DAY_MONTH_RE.finditer(text):
        keep(_resolve_month_day(int(m.group(1)), _MONTHS[m.group(2).lower()[:3]], today), m.span())
    for m in _MONTH_DAY_RE.finditer(text):
        keep(_resolve_month_day(int(m.group(2)), _MONTHS[m.group(1).lower()[:3]], today), m.span())
    for m in _DAYS_AGO_RE.finditer(text):
        keep(today - timedelta(days=int(m.group(1))), m.span())
    for pattern, offset in _RELATIVE_DATES:
        for m in pattern.finditer(text):
            if any(s <= m.start() < e for s, e in spans):
                continue
            keep(today + timedelta(days=offset), m.span())
    for m in _WEEKDAY_RE.finditer(text):
        wd = _WEEKDAYS[m.group(2).lower()]
        back = (today.weekday() - wd) % 7
        if back == 0 and m.group(1):
            back = 7
        keep(today - timedelta(days=back), m.span())
    return resolved, spans


def blank_spans(text: str, spans: list[tuple[int, int]]) -> str:
    chars = list(text)
    for start, end in spans:
        for idx in range(start, min(end, len(chars))):
            chars[idx] = " "
    return "".join(chars)


def split_segments(text: str) -> list[str]:
    """Split one line into transactions; pieces without an amount stay attached to a neighbour."""
    parts = [p.strip() for p in _SEP_RE.split(text) if p and p.strip()]
    segments: list[str] = []
    pending: list[str] = []
    for part in parts:
        _, date_spans = find_date(part, date.today())
        if find_amounts(blank_spans(part, date_spans)):
            if pending and not segments:
                part = ", ".join([*pending, part])
                pending = []
            segments.append(part)
        elif segments:
            segments[-1] = f"{segments[-1]}, {part}"
        else:
            pending.append(part)
    if pending:
        if segments:
            segments[0] = ", ".join([*pending, segments[0]])
        else:
            segments.append(", ".join(pending))
    return segments or [text]


def _name_pattern(name: str) -> re.Pattern[str] | None:
    chars = [c for c in name.lower() if c.isalnum()]
    if not chars:
        return None
    body = r"[\s\-_]*".join(re.escape(c) for c in chars)
    return re.compile(r"(?<![a-z0-9])" + body + r"(?![a-z0-9])", re.I)


def find_mentions(text: str, items: list[tuple[UUID, str]]) -> list[Mention]:
    """Match catalog names in text: full name, then a unique first or last word (≥3 chars)."""
    word_owners: dict[str, set[UUID]] = {}
    for uid, name in items:
        parts = name.lower().split()
        for word in {parts[0], parts[-1]} if parts else set():
            if len(word) >= 3:
                word_owners.setdefault(word, set()).add(uid)

    mentions: dict[UUID, Mention] = {}
    for uid, name in items:
        pattern = _name_pattern(name)
        match = pattern.search(text) if pattern else None
        parts = name.lower().split()
        if match is None and len(parts) > 1:
            for word in (parts[0], parts[-1]):
                if word_owners.get(word) == {uid}:
                    short = _name_pattern(word)
                    match = short.search(text) if short else None
                    if match is not None:
                        break
        if match is not None:
            mentions[uid] = Mention(id=uid, name=name, start=match.start(), end=match.end())
    return sorted(mentions.values(), key=lambda m: m.start)


def tokens(text: str) -> list[tuple[str, int, int]]:
    return [(m.group(0), m.start(), m.end()) for m in _TOKEN_RE.finditer(text)]


def category_key_for(text: str) -> str | None:
    lowered = text.lower()
    best: tuple[int, str] | None = None
    for key, words in CATEGORY_KEYWORDS.items():
        for word in words:
            m = re.search(r"(?<![a-z0-9])" + re.escape(word) + r"(?![a-z0-9])", lowered)
            if m and (best is None or m.start() < best[0]):
                best = (m.start(), key)
    return best[1] if best else None


def resolve_category(
    hint: str | None,
    categories: list[tuple[UUID, str, str]],
    kind: str,
) -> tuple[UUID, str] | None:
    if not hint:
        return None
    wanted_kind = "income" if kind == "income" else "expense"
    pool = [(uid, name) for uid, name, k in categories if k == wanted_kind] or [
        (uid, name) for uid, name, _ in categories
    ]
    needle = hint.strip().lower()
    for uid, name in pool:
        if name.lower() == needle:
            return uid, name
    for alias in CATEGORY_ALIASES.get(needle, ()):
        for uid, name in pool:
            if alias in name.lower():
                return uid, name
    for uid, name in pool:
        lowered = name.lower()
        if needle in lowered or lowered in needle:
            return uid, name
    return None


def merchant_key(text: str | None) -> str | None:
    if not text:
        return None
    key = " ".join(re.findall(r"[a-z0-9]+", text.lower()))
    return key[:160] or None
