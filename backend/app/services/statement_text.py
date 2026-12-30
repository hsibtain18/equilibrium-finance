"""Reading the words on a statement: column titles, amounts, dates and who was paid."""

from __future__ import annotations

import re
from datetime import date
from decimal import Decimal, InvalidOperation

# --- Column titles ----------------------------------------------------------

MONEY_ROLES = {"debit", "credit", "amount", "balance"}

_DEBIT = re.compile(r"\b(debits?|withdrawals?|dr|paid out|money out|amount out|spent)\b")
_CREDIT = re.compile(r"\b(credits?|deposits?|cr|paid in|money in|amount in|received)\b")
_TEXT = re.compile(
    r"\b(descriptions?|particulars?|details?|narrations?|narratives?|merchant|payee|remarks?|transactions?)\b"
)


def column_role(title: str) -> str | None:
    """What a column holds, going by its title. None for things we don't need, such as a cheque number."""
    name = " ".join(re.findall(r"[a-z]+", title.lower()))
    if not name or len(name) > 45:
        return None
    if re.search(r"\bdate\b", name):
        return "date"
    if re.search(r"\b(no|number|code|id|branch|limit)\b", name):
        return None
    if "balance" in name:
        return "balance"
    out, into = bool(_DEBIT.search(name)), bool(_CREDIT.search(name))
    if out and into:
        return "amount" if "amount" in name else "kind"
    if out:
        return "debit"
    if into:
        return "credit"
    if re.search(r"\bamount\b", name) or name in {"pkr", "rs", "aed", "usd", "value"}:
        return "amount"
    if re.search(r"\b(type|indicator|sign)\b", name):
        return "kind"
    return "description" if _TEXT.search(name) else None


def _preference(role: str, title: str) -> int:
    name = title.lower()
    if role == "date":
        return 0 if "trans" in name or "txn" in name or "booking" in name else 2 if "value" in name else 1
    if role == "amount":
        # A card used abroad shows two amounts; the one in the card's own currency counts.
        return 2 if re.search(r"original|foreign|fcy", name) else 0 if re.search(r"pkr|billing|local|lcy", name) else 1
    if role == "description":
        return 0 if re.search(r"desc|partic|narr|detail|merchant|payee", name) else 1
    return 0


def roles_of(titles: list[str]) -> dict[str, int]:
    roles: dict[str, int] = {}
    for i, title in enumerate(titles):
        role = column_role(title)
        if role and (role not in roles or _preference(role, title) < _preference(role, titles[roles[role]])):
            roles[role] = i
    return roles


def find_header(rows: list[list[str]]) -> tuple[int, dict[str, int]] | None:
    """The first row that has a date column and a money column."""
    for at, row in enumerate(rows[:2000]):
        filled = [c for c in row if c]
        if len(filled) < 3 or any(re.search(r"\d{3}", c) for c in filled):
            continue
        roles = roles_of(row)
        if "date" in roles and roles.keys() & {"debit", "credit", "amount"}:
            return at, roles
    return None


# --- Amounts ----------------------------------------------------------------

_NUMBER = r"(?:\d{1,3}(?:,\d{2,3})+|\d+)(?:\.\d{1,2})?"
# How an amount looks as a single printed word. A bare long number is a reference, not money.
AMOUNT_WORD = re.compile(
    r"(?i)(?:pkr|rs\.?|aed|usd|\$)?[-+(]?(?:\d{1,3}(?:,\d{2,3})+(?:\.\d{1,2})?|\d+\.\d{1,2}|\d{1,6})\)?(?:/?-|\+)?(?:cr|dr)?\.?|-|--"
)
_AMOUNT = re.compile(
    rf"(?i)\s*(?P<open>\()?\s*(?P<sign>[-+])?\s*(?:pkr|rs\.?|aed|usd|\$)?\s*(?P<sign2>[-+])?\s*(?P<num>{_NUMBER})"
    r"\s*(?P<close>\))?\s*(?P<tail>/-|[-+])?\s*(?:pkr|aed|usd)?\s*\(?(?P<mark>cr|dr|credit|debit|c|d)?\.?\)?\s*"
)


def parse_amount(text: str) -> tuple[Decimal, str | None] | None:
    """(amount, "in"/"out" when the statement says so). A negative amount means the text had a minus."""
    hit = _AMOUNT.fullmatch(text or "")
    if not hit:
        return None
    try:
        value = Decimal(hit["num"].replace(",", "")).quantize(Decimal("0.01"))
    except InvalidOperation:
        return None
    if hit["open"] or "-" in (hit["sign"], hit["sign2"], hit["tail"]):
        value = -value
    mark = (hit["mark"] or "").lower()
    return value, "in" if mark.startswith("c") else "out" if mark.startswith("d") else None


# --- Dates ------------------------------------------------------------------

_MONTHS = {m: i for i, m in enumerate("jan feb mar apr may jun jul aug sep oct nov dec".split(), 1)}
_MON = r"(?P<mon>jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?"
_CLOCK = r"(?:[ T]+\d{1,2}:\d{2}(?::\d{2}(?:\.\d+)?)?\s*(?:[ap]\.?m\.?)?)?"
_DATES = [
    re.compile(rf"(?i)(?P<y>\d{{4}})[-/.](?P<m>\d{{1,2}})[-/.](?P<d>\d{{1,2}})(?!\d){_CLOCK}"),
    re.compile(rf"(?i)(?P<a>\d{{1,2}})[-/.](?P<b>\d{{1,2}})[-/.](?P<y>\d{{4}}|\d{{2}})(?!\d){_CLOCK}"),
    re.compile(rf"(?i)(?P<d>\d{{1,2}})(?:st|nd|rd|th)?[-/ .,]*{_MON}[-/ .,']*(?P<y>\d{{4}}|\d{{2}})(?![\d:,.]){_CLOCK}"),
    re.compile(rf"(?i){_MON}[-/ ]*(?P<d>\d{{1,2}})(?:st|nd|rd|th)?[-/ ,]+(?P<y>\d{{4}})(?!\d){_CLOCK}"),
    re.compile(rf"(?i)(?P<d>\d{{1,2}})[-/ ]*{_MON}(?![a-z])"),
    re.compile(rf"(?i){_MON}[-/ ]*(?P<d>\d{{1,2}})(?![\d,.])"),
]


def _match_date(text: str) -> re.Match[str] | None:
    text = text or ""
    return next((hit for pattern in _DATES if (hit := pattern.match(text))), None)


def leading_date(text: str) -> str | None:
    """What follows the date this text starts with ("" when it is only a date), or None if there is no date."""
    text = (text or "").strip()
    hit = _match_date(text)
    return text[hit.end() :].strip() if hit else None


def numeric_parts(text: str) -> tuple[int, int] | None:
    """The first two numbers of a date like 03/04/2026, where the order is a matter of country."""
    hit = _match_date((text or "").strip())
    groups = hit.groupdict() if hit else {}
    return (int(groups["a"]), int(groups["b"])) if groups.get("a") else None


def parse_date(text: str, *, day_first: bool, until: date | None) -> tuple[date, str] | None:
    """The date at the start of the text and what follows it. `until` supplies a missing year."""
    text = (text or "").strip()
    hit = _match_date(text)
    if not hit:
        return None
    groups = hit.groupdict()
    if groups.get("a"):
        a, b = int(groups["a"]), int(groups["b"])
        day, month = (a, b) if day_first else (b, a)
    else:
        day = int(groups["d"])
        month = _MONTHS[groups["mon"][:3].lower()] if groups.get("mon") else int(groups["m"])
    try:
        if groups.get("y"):
            year = int(groups["y"])
            found = date(year + 2000 if year < 100 else year, month, day)
        else:
            end = until or date.today()
            found = date(end.year, month, 1)
            found = date(end.year - 1 if found > end else end.year, month, day)
    except ValueError:
        return None
    return (found, text[hit.end() :].strip()) if 1990 <= found.year <= 2100 else None


def statement_end(text: str) -> date | None:
    """The latest full date printed near the top, used for entries that only say "12 Dec"."""
    found = []
    for hit in re.finditer(r"(?i)\b(\d{1,2}[-/ .]?(?:[a-z]{3,9}|\d{1,2})[-/ .,]*\d{2,4}|[a-z]{3,9} \d{1,2},? \d{4})\b", text[:6000]):
        parsed = parse_date(hit[1], day_first=True, until=None)
        if parsed and not parsed[1] and re.search(r"\d{2}$", hit[1]) and parsed[0] <= date.today():
            found.append(parsed[0])
    return max(found, default=None)


# --- Who was paid -----------------------------------------------------------

_NOISE = re.compile(
    r"""(?ix)
    \b(?:pos|purchase|purch|e-?commerce|ecom|visa|master\s?card|paypak|unionpay|debit\s?card|credit\s?card|card|
       trans(?:action)?|txn|trx|payment\s+(?:to|at|for)|online|internet|mobile\s+banking|ibft|raast|funds?|
       transfer(?:red)?|trf|ft|inter\s?bank|incoming|outgoing|received|sent|local|international|
       ref(?:erence)?(?:\s?no)?|stan|rrn|auth(?:\s?code)?|terminal|tid|mid|no|via|a/?c|account|iban|pkr|rs)\b[.:#]*
    """
)
_CODES = re.compile(r"(?i)\b(?:[a-z]{0,4}[\d*x]*\d[\d*x-]{3,}[a-z\d]*|\d{1,2}:\d{2}(?::\d{2})?|pk\d{2}[a-z]{4}\w+|\d+)\b|[*#|_]+")
_PLACES = re.compile(
    r"(?i)[\s,-]+(?:lahore|karachi|islamabad|rawalpindi|faisalabad|multan|peshawar|quetta|sialkot|gujranwala|"
    r"hyderabad|dubai|abu dhabi|sharjah|pakistan|pak|pk|ae|uae|usa|us)\s*$"
)
# A card, account or phone number, even when partly hidden (4521XXXX9981) or an IBAN.
_LONG_NUMBER = re.compile(r"(?<![\w*])(?!\d{1,2}-\w{2,3}-\d{2,4}(?!\w))(?=[\w*-]*\d{4})(?=(?:[A-Z]*[\d*Xx-]){8})[\w*-]{8,}")


def safe_note(text: str) -> str:
    """The bank's own wording, with card, account and phone numbers cut to their last four digits."""
    return _LONG_NUMBER.sub(lambda m: "•" + re.sub(r"\D", "", m[0])[-4:], text)[:300].strip()


def readable_name(text: str) -> str | None:
    """ "POS PURCHASE 4521XXXX KFC GULBERG LAHORE PK" -> "KFC Gulberg"."""
    name = re.sub(r"\s+[A-Z]{3}\s+Amount\b.*$", "", text)  # a foreign purchase's currency and rate
    name = re.sub(r"(?i)(?<=\w)[\s,]+(?:www\.)?[\w-]+\.com\b\S*$", "", name)  # the shop's name again, as a website
    name = re.sub(r"\b\d{1,2}[-/][\w]{2,3}[-/]\d{2,4}\b", " ", name)
    name = _CODES.sub(" ", _NOISE.sub(" ", name))
    name = re.sub(r"(?i)\b(?:to|from|at|by|for|of)\b\s*$|^\s*(?:to|from|at|by|for)\b", " ", " ".join(name.split()))
    name = re.sub(r"\s+([,.])", r"\1", name).strip(" -,./:;()&")
    while (shorter := _PLACES.sub("", name)) != name and shorter.strip():
        name = shorter.strip(" -,./:;")
    if len(re.sub(r"[^A-Za-z\u0600-\u06ff]", "", name)) < 2:
        return None
    if name.isupper() or name.islower():
        name = " ".join(w if len(w) <= 3 and w.isupper() and w not in _SMALL else w.capitalize() for w in name.split())
    return name[:80].strip()


# Short words that are not initials, unlike KFC or PSO.
_SMALL = {"THE", "AND", "OF", "SON", "NEW", "ALI", "OIL", "BAR", "TEA", "AL", "UL", "EL", "BIN", "HAJ"}

# What the words on the statement say about the kind of spending. First match wins.
KEYWORDS: list[tuple[str, re.Pattern[str]]] = [
    (category, re.compile(rf"(?i)\b(?:{words})\b"))
    for category, words in (
        ("Fuel", r"service station|service stat|filling station|petrol(?:eum)?|fuels?|gas station|cng|pso|shell|total parco|"
                 r"attock|caltex|hascol|byco|adnoc|enoc|eppco|chevron|exxon"),
        ("Health", r"pharmac(?:y|ies)|hospitals?|clinics?|medic(?:al|os|ine)s?|chemists?|laborator(?:y|ies)|diagnostics?|dental"),
        ("Food", r"restaurants?|cafe|coffee|pizza|burgers?|bakers?|bakery|bakers|sweets|biryani|grill(?:ed)?|kitchen|bbq|"
                 r"tikka|karahi|foods?|dining|ice cream|chai|shawarma|broast"),
        ("Groceries", r"super ?markets?|super ?stores?|mart|hyper ?markets?|grocer(?:y|s|ies)|cash (?:and|&) carry|"
                      r"departmental|general store|kiryana|karyana"),
        ("Mobile", r"telenor|jazz(?! ?cash)|zong|ufone|onic|mobile (?:top ?up|load)|easy ?load|top ?up|etisalat|du|verizon|t-mobile"),
        ("Utilities", r"electric(?:ity)?|utility|utilities|bill payment|gas bill|water bill|internet bill|1bill|kuickpay"),
        ("Travel", r"airlines?|airways|hotels?|guest house|travels?|booking\.com|airbnb"),
        ("Transport", r"parking|toll|m-?tag|taxi|rides?|metro bus|railways?"),
        ("Entertainment", r"cinemas?|cineplex|netflix|spotify|youtube|steam|playstation|subscription"),
        ("Shopping", r"garments?|fabrics?|cloth(?:ing|es)?|fashion|shoes?|boutique|mall|stores?|electronics|traders|textiles?"),
    )
]
BANK_FEE = re.compile(
    r"(?i)\b(?:fees?|charges?|fed|excise|withholding|w\.?h\.?t|sms alerts?|service tax|sales tax|advance tax|mark-?up charged|late payment|zakat)\b"
)
CASH_OUT = re.compile(r"(?i)\b(?:atm|cash (?:withdrawal|wdl|wd|advance)|cwd|cash cheque)\b")
CARD_PAYMENT = re.compile(
    r"(?i)\b(?:(?:credit )?card (?:bill )?payment|cc payment|payment (?:-|rec[a-z]{0,4}ved|thank)|thank you|bill payment received|"
    r"auto ?pay(?:ment)?|direct debit payment)\b"
)
CARD_BILL = re.compile(r"(?i)\b(?:credit card (?:bill|payment)|cc (?:bill|payment)|card bill payment)\b")
SALARY = re.compile(r"(?i)\b(?:salary|payroll|wages)\b")
PROFIT = re.compile(r"(?i)\b(?:profit|interest|dividend)\b")
REFUND = re.compile(r"(?i)\b(?:refund(?:ed)?|revers(?:al|ed)|cash ?back|chargeback)\b")
MONEY_IN = re.compile(
    r"(?i)\b(?:salary|payroll|deposit(?:ed)?|received|incoming|refund|reversal|cash ?back|profit|credit(?:ed)?(?! card)|"
    r"transfer from|payment (?:received|thank)|thank you)\b"
)
OPENING = re.compile(r"(?i)\b(?:opening bal(?:ance)?|previous balance|brought forward|b/f|balance b/?f|starting balance)\b")
CLOSING = re.compile(r"(?i)\b(?:closing bal(?:ance)?|carried forward|c/f|ending balance|new balance|current balance|total balance)\b")
NOT_AN_ENTRY = re.compile(
    r"(?i)^\W*(?:(?:sub|grand)? ?totals?\b|page \d|\*+ ?end|statement|this is a|computer generated|end of|note:|continued)"
)
