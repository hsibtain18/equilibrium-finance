"""Opens a bank or card statement and returns it as plain rows of text cells.

PDF, Excel (.xlsx and .xls), CSV and the web pages some banks save with an .xls name all end up in
the same shape, so everything after this works the same for every bank. Nothing is written to disk.
"""

from __future__ import annotations

import csv
import io
import re
import zipfile
from dataclasses import dataclass
from datetime import date, datetime, time
from html.parser import HTMLParser

from app.services.auth import AuthError
from app.services.statement_text import AMOUNT_WORD, MONEY_ROLES, column_role, find_header, leading_date

MAX_BYTES = 10_000_000
MAX_PAGES = 100
MAX_ROWS = 20_000
MAX_UNZIPPED = 150_000_000
OLE_MAGIC = b"\xd0\xcf\x11\xe0"

LOCKED = "This file is locked. Enter its password to open it."
WRONG_PASSWORD = "That password didn't open the file. Try again."
UNREADABLE = "We couldn't open this file. Download the statement again and try once more."
SCANNED = (
    "This PDF is a scan or photo, so there is no text to read. "
    "Download the statement from your bank's app or website instead."
)
UNSUPPORTED = "Choose a PDF, Excel or CSV statement."

Rows = list[list[str]]


class FileLocked(AuthError):
    """Shown as a password box in the app."""

    def __init__(self, tried: bool) -> None:
        super().__init__(WRONG_PASSWORD if tried else LOCKED, status_code=423)


@dataclass
class Sheet:
    rows: Rows
    text: str = ""  # everything printed on the first pages, for the statement year


def open_statement(data: bytes, filename: str, password: str | None) -> Sheet:
    if not data:
        raise AuthError("This file is empty.", status_code=422)
    if len(data) > MAX_BYTES:
        raise AuthError("This file is too large (max 10 MB).", status_code=413)
    head = data[:1024].lstrip()
    try:
        if b"%PDF-" in data[:1024]:
            return _pdf(data, password)
        if data.startswith(OLE_MAGIC):
            return _old_office(data, password)
        if data.startswith(b"PK"):
            return Sheet(_xlsx(data))
        if head[:1] == b"<":
            return Sheet(_html(_decode(data)))
        if filename.lower().rsplit(".", 1)[-1] in {"csv", "tsv", "txt", "xls"}:
            return Sheet(_csv(_decode(data)))
    except AuthError:
        raise
    except Exception as exc:  # a damaged file can fail anywhere inside these libraries
        raise AuthError(UNREADABLE, status_code=422) from exc
    raise AuthError(UNSUPPORTED, status_code=422)


def _clean(value: object) -> str:
    if value is None:
        return ""
    if isinstance(value, datetime):
        return value.date().isoformat()
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, time):
        return ""
    if isinstance(value, float):
        return f"{value:.2f}"
    return " ".join(str(value).replace("\x00", "").split())


# --- CSV and web pages ------------------------------------------------------


def _decode(data: bytes) -> str:
    if data[:2] in (b"\xff\xfe", b"\xfe\xff"):
        return data.decode("utf-16")
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError:
        return data.decode("cp1252", errors="replace")


def _csv(text: str) -> Rows:
    lines = text.splitlines()[:200]
    # The separator that splits the most lines into three or more parts.
    best = max(",;\t|", key=lambda sep: sum(line.count(sep) >= 2 for line in lines))
    rows: Rows = []
    for row in csv.reader(io.StringIO(text), delimiter=best):
        rows.append([_clean(c) for c in row])
        if len(rows) >= MAX_ROWS:
            break
    return rows


class _Tables(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.rows: Rows = []
        self.cell: list[str] | None = None

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag == "tr" and len(self.rows) < MAX_ROWS:
            self.rows.append([])
        elif tag in ("td", "th"):
            self._close()
            self.cell = []
        elif tag == "br" and self.cell is not None:
            self.cell.append(" ")

    def handle_data(self, data: str) -> None:
        if self.cell is not None:
            self.cell.append(data)

    def handle_endtag(self, tag: str) -> None:
        if tag in ("td", "th", "tr"):
            self._close()

    def _close(self) -> None:
        if self.cell is not None and self.rows:
            self.rows[-1].append(_clean("".join(self.cell)))
        self.cell = None


def _html(text: str) -> Rows:
    parser = _Tables()
    parser.feed(text)
    return parser.rows


# --- Excel ------------------------------------------------------------------


def _best_sheet(sheets: list[Rows]) -> Rows:
    """The sheet that has a statement table, or else the longest one."""
    for rows in sheets:
        if find_header(rows) is not None:
            return rows
    return max(sheets, key=len, default=[])


def _xlsx(data: bytes) -> Rows:
    from openpyxl import load_workbook

    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        if sum(item.file_size for item in archive.infolist()) > MAX_UNZIPPED:
            raise AuthError("This file is too large (max 10 MB).", status_code=413)
        if "xl/workbook.xml" not in archive.namelist():
            raise AuthError(UNSUPPORTED, status_code=422)
    book = load_workbook(io.BytesIO(data), read_only=True, data_only=True)
    try:
        sheets = []
        for sheet in book.worksheets:
            # Some banks write a wrong sheet size, which would hide most of the rows.
            sheet.reset_dimensions()
            sheets.append([[_clean(c) for c in row] for row in sheet.iter_rows(max_row=MAX_ROWS, values_only=True)])
        return _best_sheet(sheets)
    finally:
        book.close()


def _old_office(data: bytes, password: str | None) -> Sheet:
    """An .xls file, or an .xlsx file locked with a password (stored in the same outer format)."""
    import msoffcrypto

    office = msoffcrypto.OfficeFile(io.BytesIO(data))
    if office.is_encrypted():
        if not password:
            raise FileLocked(tried=False)
        opened = io.BytesIO()
        try:
            office.load_key(password=password)
            office.decrypt(opened)
        except Exception as exc:
            raise FileLocked(tried=True) from exc
        data = opened.getvalue()
        if data.startswith(b"PK"):
            return Sheet(_xlsx(data))
    return Sheet(_xls(data))


def _xls(data: bytes) -> Rows:
    import xlrd

    book = xlrd.open_workbook(file_contents=data)

    def value(cell: xlrd.sheet.Cell) -> str:
        if cell.ctype == xlrd.XL_CELL_DATE:
            return _clean(xlrd.xldate_as_datetime(cell.value, book.datemode))
        return _clean(cell.value)

    return _best_sheet(
        [[[value(c) for c in sheet.row(r)] for r in range(min(sheet.nrows, MAX_ROWS))] for sheet in book.sheets()]
    )


# --- PDF --------------------------------------------------------------------


def _pdf(data: bytes, password: str | None) -> Sheet:
    import pdfplumber
    from pdfminer.pdfdocument import PDFPasswordIncorrect

    try:
        pdf = pdfplumber.open(io.BytesIO(data), password=password or "")
    except Exception as exc:
        if any(isinstance(e, PDFPasswordIncorrect) for e in (exc, *exc.args, exc.__cause__, exc.__context__)):
            raise FileLocked(tried=bool(password)) from exc
        raise
    with pdf:
        if len(pdf.pages) > MAX_PAGES:
            raise AuthError(f"This PDF is too long (max {MAX_PAGES} pages).", status_code=422)
        ruled: Rows = []
        pages: list[list[list[dict]]] = []
        text: list[str] = []
        for page in pdf.pages:
            # Some banks print each row again on top of itself, many times over.
            page = page.dedupe_chars(tolerance=1)
            words = page.extract_words(x_tolerance=1.5, y_tolerance=3)
            lines = _lines(words)
            pages.append(lines)
            if len(text) < 200:
                text += [" ".join(w["text"] for w in line) for line in lines]
            for table in page.extract_tables({"text_x_tolerance": 1.5}):
                ruled += [[_clean(c) for c in row] for row in table] + [[]]
            page.close()  # frees the page's memory before the next one
    if not any(pages):
        raise AuthError(SCANNED, status_code=422)
    rows = ruled if _usable(ruled) else _by_position(pages) or _without_header(pages)
    return Sheet(rows, "\n".join(text))


def _usable(rows: Rows) -> bool:
    """Drawn tables are trusted only when each row is one transaction, not a whole page in one cell."""
    found = find_header(rows)
    if found is None:
        return False
    at, roles = found
    dates = [row[roles["date"]] for row in rows[at + 1 :] if len(row) > roles["date"] and row[roles["date"]]]
    after = [leading_date(d) for d in dates]
    single = [rest for rest in after if rest is not None and leading_date(rest) is None]
    return bool(single) and len(single) >= len(dates) * 0.6


def _lines(words: list[dict]) -> list[list[dict]]:
    lines: list[list[dict]] = []
    for word in sorted(words, key=lambda w: (w["top"], w["x0"])):
        if lines and abs(lines[-1][0]["top"] - word["top"]) <= 3:
            lines[-1].append(word)
        else:
            lines.append([word])
    return [sorted(line, key=lambda w: w["x0"]) for line in lines]


@dataclass
class _Column:
    name: str
    x0: float
    x1: float

    @property
    def role(self) -> str | None:
        return column_role(self.name)

    def distance(self, word: dict) -> float:
        middle = abs((self.x0 + self.x1) / 2 - (word["x0"] + word["x1"]) / 2)
        return min(abs(self.x1 - word["x1"]), abs(self.x0 - word["x0"]), middle)


def _columns(line: list[dict]) -> list[_Column]:
    """Header words that sit close together are one title: "Value Date", "Cheque No"."""
    columns: list[_Column] = []
    for word in line:
        last = columns[-1] if columns else None
        if last and word["x0"] - last.x1 < 6 and not (last.role in MONEY_ROLES and column_role(word["text"]) in MONEY_ROLES):
            last.name += " " + word["text"]
            last.x1 = word["x1"]
        else:
            columns.append(_Column(word["text"], word["x0"], word["x1"]))
    return columns


def _header_columns(lines: list[list[dict]], at: int) -> tuple[list[_Column], int] | None:
    """The table header at this line, which may be printed over two lines. Also how many lines it takes."""
    one = _columns(lines[at])
    if find_header([[c.name for c in one]]):
        two = lines[at + 1] if at + 1 < len(lines) else []
        # A second header line such as "(PKR)" or "No." only adds to the titles above it.
        extra = bool(two) and two[0]["top"] - lines[at][0]["top"] < 16 and not leading_date(
            " ".join(w["text"] for w in two)
        ) and all(re.fullmatch(r"\(?[A-Za-z.]{1,8}\)?", w["text"]) for w in two) and len(two) <= len(one)
        return one, 2 if extra else 1
    if at + 1 < len(lines) and lines[at + 1][0]["top"] - lines[at][0]["top"] < 16:
        merged = [_Column(c.name, c.x0, c.x1) for c in one]
        for low in _columns(lines[at + 1]):
            over = next((c for c in merged if c.x0 - 4 < low.x1 and low.x0 < c.x1 + 4), None)
            if over:
                over.name += " " + low.name
                over.x0, over.x1 = min(over.x0, low.x0), max(over.x1, low.x1)
            else:
                merged.append(low)
        merged.sort(key=lambda c: c.x0)
        if len(merged) <= 12 and find_header([[c.name for c in merged]]):
            return merged, 2
    return None


def _by_position(pages: list[list[list[dict]]]) -> Rows:
    """Rebuild the table from where each word is printed, using the column titles as a guide."""
    rows: Rows = []
    columns: list[_Column] = []
    for lines in pages:
        rows.append([])
        skip = 0
        last_top = None
        for at, line in enumerate(lines):
            if skip:
                skip -= 1
                last_top = line[0]["top"]
                continue
            header = _header_columns(lines, at)
            if header:
                columns, skip = header[0], header[1] - 1
                rows.append([c.name for c in columns])
            elif columns:
                # A gap means the table ended, so a footer is not read as part of the last entry.
                if last_top is not None and line[0]["top"] - last_top > 22:
                    rows.append([])
                rows.append(_cells(line, columns))
            last_top = line[0]["top"]
    return rows if columns else []


def _cells(line: list[dict], columns: list[_Column]) -> list[str]:
    money = [c for c in columns if c.role in MONEY_ROLES]
    words = [c for c in columns if c.role not in MONEY_ROLES] or columns
    edge = min(c.x0 for c in money) - 45
    cells: dict[int, list[str]] = {id(c): [] for c in columns}
    last_money: _Column | None = None
    for word in line:
        text = word["text"]
        near = min(money, key=lambda c: c.distance(word))
        if word["x1"] > edge and re.fullmatch(r"[-–—]+", text):
            continue  # an empty amount
        if word["x1"] > edge and near.distance(word) < 45 and AMOUNT_WORD.fullmatch(text):
            last_money = near
            if cells[id(near)]:  # the number before it was part of the description
                cells[id(words[-1])] += cells[id(near)]
            cells[id(near)] = [text]
        elif last_money and re.fullmatch(r"(?i)\(?(cr|dr)\.?\)?", text):
            cells[id(last_money)].append(text)
        else:
            # Text starts at or after its own title's left edge, unless the title is centred.
            before = [c for c in words if c.x0 - 4 <= word["x0"]]
            cells[id(before[-1] if before else words[0])].append(text)
    return [" ".join(cells[id(c)]) for c in columns]


def _without_header(pages: list[list[list[dict]]]) -> Rows:
    """No column titles: keep lines that start with a date and end with amounts."""
    found: list[tuple[str, list[dict]]] = []
    edges: list[float] = []
    for lines in pages:
        for line in lines:
            amounts: list[dict] = []
            rest = list(line)
            while rest and (AMOUNT_WORD.fullmatch(rest[-1]["text"]) or re.fullmatch(r"(?i)cr|dr", rest[-1]["text"])):
                word = rest.pop()
                if amounts and re.fullmatch(r"(?i)cr|dr", amounts[0]["text"]) and len(amounts[0]["text"]) == 2:
                    word = {**word, "text": f"{word['text']} {amounts.pop(0)['text']}"}
                amounts.insert(0, word)
            text = " ".join(w["text"] for w in rest)
            if amounts and leading_date(text) is not None:
                found.append((text, amounts))
                for word in amounts:
                    if not any(abs(edge - word["x1"]) < 12 for edge in edges):
                        edges.append(word["x1"])
    edges.sort()
    rows = []
    for text, amounts in found:
        cells = [""] * len(edges)
        for word in amounts:
            cells[min(range(len(edges)), key=lambda i: abs(edges[i] - word["x1"]))] = word["text"]
        rest = leading_date(text) or ""
        rows.append([text[: len(text) - len(rest)].strip() if rest else text, rest, *cells])
    if not rows:
        return []
    titles = {1: ["Amount"], 2: ["Amount", "Balance"], 3: ["Debit", "Credit", "Balance"]}.get(len(edges))
    return [["Date", "Description", *titles], *rows] if titles else rows
