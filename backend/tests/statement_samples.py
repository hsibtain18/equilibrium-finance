"""Made-up statements in the styles banks use. No real person's data."""

from __future__ import annotations

import io

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.pdfencrypt import StandardEncryption
from reportlab.pdfgen import canvas
from reportlab.platypus import SimpleDocTemplate, Table, TableStyle

HEAD = ["Date", "Particulars", "Cheque No", "Debit", "Credit", "Balance"]
BANK = [
    ("01-Nov-2026", "SALARY NOV ACME PVT LTD", "", "", "185,000.00", "235,000.00"),
    ("03-Nov-2026", "POS PURCHASE 4521XXXXXXXX9981 KFC GULBERG LAHORE PK", "", "1,850.00", "", "233,150.00"),
    ("04-Nov-2026", "POS PURCHASE AL MADINA SERVICE STATION LAHORE", "", "6,000.00", "", "227,150.00"),
    ("05-Nov-2026", "ATM CASH WITHDRAWAL 0042 DHA", "", "20,000.00", "", "207,150.00"),
    ("07-Nov-2026", "IBFT TO AHMED RAZA PK36MEZN0001230101234567", "", "15,000.00", "", "192,150.00"),
    ("09-Nov-2026", "SMS ALERT CHARGES", "", "150.00", "", "192,000.00"),
]


def ruled_pdf(password: str | None = None) -> bytes:
    out = io.BytesIO()
    lock = StandardEncryption(password, strength=128) if password else None
    doc = SimpleDocTemplate(out, pagesize=A4, encrypt=lock)
    table = Table([HEAD, *BANK], colWidths=[65, 220, 50, 60, 60, 65], repeatRows=1)
    table.setStyle(TableStyle([("GRID", (0, 0), (-1, -1), 0.5, colors.black), ("FONTSIZE", (0, 0), (-1, -1), 6)]))
    doc.build([table])
    return out.getvalue()


def plain_pdf() -> bytes:
    """No lines, newest page order, wrapped descriptions, a repeated header and a footer on each page."""
    out = io.BytesIO()
    page = canvas.Canvas(out, pagesize=A4)
    balance = 50_000.0
    n = 0
    for sheet in range(2):
        page.setFont("Helvetica", 8)
        page.drawString(40, 800, "Example Bank Limited")
        page.drawString(40, 788, "Statement Period 01/11/2026 to 30/11/2026")
        y = 750
        for x, title in ((40, "Txn Date"), (100, "Value Date"), (165, "Description")):
            page.drawString(x, y, title)
        for x, title in ((420, "Withdrawal"), (490, "Deposit"), (560, "Balance")):
            page.drawRightString(x, y, title)
        if sheet == 0:
            y -= 14
            page.drawString(165, y, "Opening Balance")
            page.drawRightString(560, y, "50,000.00")
        for _ in range(12):
            n += 1
            y -= 14
            day = f"{n:02d}/11/2026"
            page.drawString(40, y, day)
            page.drawString(100, y, day)
            page.drawString(165, y, f"POS KFC DHA BRANCH {n}")
            if n % 6 == 0:
                balance += 9_000
                page.drawRightString(490, y, "9,000.00")
            else:
                balance -= 1_000 + n
                page.drawRightString(420, y, f"{1000 + n:,.2f}")
            page.drawRightString(560, y, f"{balance:,.2f}")
            y -= 10
            page.drawString(165, y, "Karachi Pakistan")
        page.drawString(40, 40, "This is a computer generated statement and needs no signature.")
        page.drawString(500, 40, f"Page {sheet + 1} of 2")
        page.showPage()
    page.save()
    return out.getvalue()


def card_pdf() -> bytes:
    """A credit card: dates without a year, one amount column, CR only on payments and refunds."""
    out = io.BytesIO()
    page = canvas.Canvas(out, pagesize=A4)
    page.setFont("Helvetica", 9)
    page.drawString(40, 800, "Credit Card Statement")
    page.drawString(40, 786, "Statement Date 05 Jan 2026")
    page.drawString(40, 772, "Credit Limit 300,000.00")
    y = 740
    page.drawString(40, y, "Transaction Date")
    page.drawString(130, y, "Posting Date")
    page.drawString(210, y, "Description")
    page.drawRightString(540, y, "Amount (PKR)")
    for day, posted, text, amount in (
        ("12 Dec", "13 Dec", "KFC JOHAR TOWN LAHORE", "2,450.00"),
        ("18 Dec", "19 Dec", "PSO MODEL TOWN SERVICE STATION", "7,500.00"),
        ("22 Dec", "22 Dec", "PAYMENT RECEIVED - THANK YOU", "25,000.00 CR"),
        ("02 Jan", "03 Jan", "DARAZ.PK KARACHI", "3,199.00"),
    ):
        y -= 15
        page.drawString(40, y, day)
        page.drawString(130, y, posted)
        page.drawString(210, y, text)
        page.drawRightString(555 if "CR" in amount else 540, y, amount)
    page.save()
    return out.getvalue()


def stacked_card_pdf(*, leave_out: int | None = None) -> bytes:
    """A ruled card statement that prints every row again on top of itself, fewer times further down.
    Purchases are unmarked, the payment is negative, and the balances are only printed around the list."""
    head = ["Transaction Date", "Posting Date", "Description", "Transaction Amount (FCY)", "Transaction Amount(PKR)"]
    rows = [
        ("", "", "Previous Balance", "", "10,000.00"),
        ("Oct 10, 2026", "Oct 12, 2026", "KFC, KARACHI", "", "420.00"),
        ("Oct 11, 2026", "Oct 12, 2026", "AL MADINA SERVICE STATION, KARACHI", "", "1,750.00"),
        ("Oct 20, 2026", "Oct 21, 2026", "Netflix.com USD Amount: 4.00\nUSD Conversion Rate: 280.00", "PKR 1,120.00", "1,131.20"),
        ("Oct 21, 2026", "Oct 21, 2026", "FED on Foreign Transaction Fee", "", "8.00"),
        ("Nov 02, 2026", "Nov 03, 2026", "Payment Receieved", "", "-8,000.00"),
        ("Nov 08, 2026", "Nov 09, 2026", "AL FATAH STORE, KARACHI", "", "4,000.00"),
        ("", "", "1234000011112222 SUB TOTAL", "", "4,000.00"),
        ("", "", "TOTAL", "", "9,309.20"),
    ]
    if leave_out is not None:
        del rows[leave_out]
    out = io.BytesIO()
    page = canvas.Canvas(out, pagesize=A4)
    page.setFont("Helvetica", 7)
    page.drawString(40, 800, "Statement Date Nov 15, 2026")
    page.drawString(300, 788, "Current Balance: PKR 9,309.20")
    edges = [40, 110, 180, 380, 470, 560]
    top, height = 750, 24
    page.grid(edges, [top - height * i for i in range(len(rows) + 2)])
    for at, row in enumerate([head, *rows]):
        for _ in range(len(rows) + 1 - at):
            for x, cell in zip(edges, row):
                for line, text in enumerate(cell.split("\n")):
                    page.drawString(x + 3, top - height * at - 10 - 9 * line, text)
    page.save()
    return out.getvalue()


def scanned_pdf() -> bytes:
    out = io.BytesIO()
    page = canvas.Canvas(out, pagesize=A4)
    page.rect(50, 50, 400, 600, fill=1)
    page.save()
    return out.getvalue()


def excel(password: str | None = None) -> bytes:
    from datetime import datetime

    from openpyxl import Workbook

    book = Workbook()
    sheet = book.active
    sheet.append(["Example Bank"])
    sheet.append([])
    sheet.append(HEAD)
    for day, text, cheque, debit, credit, balance in BANK:
        money = [float(v.replace(",", "")) if v else None for v in (debit, credit, balance)]
        sheet.append([datetime.strptime(day, "%d-%b-%Y"), text, cheque, *money])
    out = io.BytesIO()
    book.save(out)
    if not password:
        return out.getvalue()
    from msoffcrypto.format.ooxml import OOXMLFile

    locked = io.BytesIO()
    OOXMLFile(io.BytesIO(out.getvalue())).encrypt(password, locked)
    return locked.getvalue()


def web_page_xls() -> bytes:
    rows = "".join("<tr>" + "".join(f"<td>{c}</td>" for c in r) + "</tr>" for r in [HEAD, *BANK])
    return f"<html><body><table>{rows}</table></body></html>".encode()
