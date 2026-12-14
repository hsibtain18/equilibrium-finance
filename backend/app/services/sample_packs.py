"""Country sample packs: the fake-but-realistic ledger a new profile can explore.

One pack per supported country, each in that country's own currency, with local banks, local
merchants and local-sounding friends. The packs only describe data; `sample_data.py` loads them.

Merchants named in a pack are just text on sample transactions. The verified merchant lists that
power search (K-Electric, DEWA, Con Edison, ...) live in `app/data/merchants*.json` and are
permanent, so clearing a sample pack never removes them.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal


def D(value: str) -> Decimal:
    return Decimal(value)


@dataclass(frozen=True)
class Friend:
    name: str
    email: str | None = None
    phone: str | None = None


@dataclass(frozen=True)
class Bill:
    note: str
    merchant: str
    category: str
    total: Decimal
    days_ago: int
    friends: tuple[str, ...]


@dataclass(frozen=True)
class SamplePack:
    country: str
    currency: str
    tag: str
    main_account: str
    cash_account: str
    accounts: tuple[tuple[str, str, Decimal], ...]
    # (type, account, category, amount, days_ago, note, merchant)
    transactions: tuple[tuple[str, str, str, Decimal, int, str, str | None], ...]
    atm: Decimal
    friends: tuple[Friend, ...]
    bills: tuple[Bill, ...]
    # (bill index, friend, amount they paid back or None for all of it, note)
    paybacks: tuple[tuple[int, str, Decimal | None, str], ...]
    i_owe: tuple[str, Decimal, str]
    trip: str
    trip_members: tuple[str, ...]
    budgets: tuple[tuple[str, Decimal], ...]
    goals: tuple[tuple[str, Decimal, Decimal], ...]
    categories: tuple[tuple[str, str, str], ...] = field(
        default=(
            ("Food", "expense", "restaurant"),
            ("Transport", "expense", "directions_bus"),
            ("Shopping", "expense", "shopping_bag"),
            ("Bills", "expense", "receipt_long"),
            ("Health", "expense", "medical_services"),
            ("Salary", "income", "payments"),
            ("Freelance", "income", "work"),
        )
    )


PAKISTAN = SamplePack(
    country="PK",
    currency="PKR",
    tag="pakistan",
    main_account="HBL Current",
    cash_account="Cash",
    accounts=(
        ("HBL Current", "bank", D("185000.00")),
        ("Cash", "cash", D("12500.00")),
        ("SadaPay", "wallet", D("8400.00")),
        ("Meezan Credit", "credit", D("-22000.00")),
        ("JazzCash", "wallet", D("3200.00")),
    ),
    transactions=(
        ("expense", "HBL Current", "Food", D("2450.00"), 1, "Dinner", "Kaybees"),
        ("expense", "Cash", "Transport", D("350.00"), 1, "Rickshaw", None),
        ("expense", "SadaPay", "Shopping", D("1890.00"), 2, "Groceries", "Imtiaz"),
        ("expense", "HBL Current", "Bills", D("6200.00"), 3, "Electricity", "K-Electric"),
        ("income", "HBL Current", "Salary", D("250000.00"), 5, "Monthly salary", "Employer"),
        ("expense", "Meezan Credit", "Shopping", D("4500.00"), 4, "Online order", "Daraz"),
        ("expense", "HBL Current", "Food", D("980.00"), 0, "Coffee + brunch", "Second Cup"),
        ("expense", "JazzCash", "Transport", D("180.00"), 0, "Careem top-up", "Careem"),
    ),
    atm=D("5000.00"),
    friends=(
        Friend("Sara Khan", "sara.sample@example.com", "+923001112200"),
        Friend("Ali Raza", "ali.sample@example.com", "+923001112201"),
        Friend("Uncle Bilal"),
        Friend("Hamza Sheikh", "hamza.sample@example.com"),
        Friend("Ayesha Malik", "ayesha.sample@example.com", "+923001112203"),
        Friend("Zainab Noor"),
        Friend("Hassan Iqbal", None, "+923001112205"),
    ),
    bills=(
        Bill("Dinner at Kaybees", "Kaybees", "Food", D("6000.00"), 3, ("Sara Khan", "Ali Raza", "Hamza Sheikh")),
        Bill("Groceries", "Imtiaz", "Shopping", D("4800.00"), 2, ("Sara Khan", "Ali Raza", "Ayesha Malik")),
        Bill("Birthday cake", "Bread & Beyond", "Food", D("2400.00"), 1, ("Sara Khan", "Ali Raza", "Ayesha Malik", "Zainab Noor")),
        Bill("Uber to airport", "Careem", "Transport", D("1500.00"), 0, ("Ali Raza", "Hassan Iqbal")),
    ),
    paybacks=(
        (0, "Sara Khan", D("1000.00"), "JazzCash"),
        (1, "Ayesha Malik", None, "Cash"),
    ),
    i_owe=("Ali Raza", D("800.00"), "Careem share"),
    trip="Murree trip",
    trip_members=("Sara Khan", "Ali Raza"),
    budgets=(("Food", D("25000.00")), ("Transport", D("8000.00"))),
    goals=(
        ("Emergency fund", D("500000.00"), D("125000.00")),
        ("Umrah savings", D("400000.00"), D("95000.00")),
    ),
)

UAE = SamplePack(
    country="AE",
    currency="AED",
    tag="uae",
    main_account="Emirates NBD Current",
    cash_account="Cash",
    accounts=(
        ("Emirates NBD Current", "bank", D("18500.00")),
        ("Cash", "cash", D("850.00")),
        ("Careem Pay", "wallet", D("240.00")),
        ("ADCB Credit Card", "credit", D("-2300.00")),
        ("Mashreq Neo", "bank", D("6200.00")),
    ),
    transactions=(
        ("expense", "Emirates NBD Current", "Food", D("86.00"), 1, "Dinner", "Al Mallah"),
        ("expense", "Cash", "Transport", D("12.00"), 1, "Nol top-up", "RTA Nol"),
        ("expense", "Mashreq Neo", "Shopping", D("214.00"), 2, "Groceries", "Carrefour"),
        ("expense", "Emirates NBD Current", "Bills", D("480.00"), 3, "Electricity and water", "DEWA"),
        ("income", "Emirates NBD Current", "Salary", D("18000.00"), 5, "Monthly salary", "Employer"),
        ("expense", "ADCB Credit Card", "Shopping", D("349.00"), 4, "Online order", "Noon"),
        ("expense", "Emirates NBD Current", "Food", D("62.00"), 0, "Coffee + brunch", "Costa Coffee"),
        ("expense", "Careem Pay", "Transport", D("35.00"), 0, "Careem ride", "Careem"),
        ("expense", "Emirates NBD Current", "Bills", D("295.00"), 6, "Mobile plan", "Etisalat"),
    ),
    atm=D("1000.00"),
    friends=(
        Friend("Layla Hassan", "layla.sample@example.com", "+971501112200"),
        Friend("Omar Khalid", "omar.sample@example.com", "+971501112201"),
        Friend("Uncle Rashid"),
        Friend("Yusuf Ali", "yusuf.sample@example.com"),
        Friend("Mariam Saeed", "mariam.sample@example.com", "+971501112203"),
        Friend("Noor Ahmed"),
        Friend("Faisal Qureshi", None, "+971501112205"),
    ),
    bills=(
        Bill("Dinner at Zaatar w Zeit", "Zaatar w Zeit", "Food", D("480.00"), 3, ("Layla Hassan", "Omar Khalid", "Yusuf Ali")),
        Bill("Groceries", "Spinneys", "Shopping", D("360.00"), 2, ("Layla Hassan", "Omar Khalid", "Mariam Saeed")),
        Bill("Birthday cake", "Magnolia Bakery", "Food", D("240.00"), 1, ("Layla Hassan", "Omar Khalid", "Mariam Saeed", "Noor Ahmed")),
        Bill("Careem to the airport", "Careem", "Transport", D("150.00"), 0, ("Omar Khalid", "Faisal Qureshi")),
    ),
    paybacks=(
        (0, "Layla Hassan", D("80.00"), "Careem Pay"),
        (1, "Mariam Saeed", None, "Cash"),
    ),
    i_owe=("Omar Khalid", D("60.00"), "Careem share"),
    trip="Hatta weekend",
    trip_members=("Layla Hassan", "Omar Khalid"),
    budgets=(("Food", D("2500.00")), ("Transport", D("800.00"))),
    goals=(
        ("Emergency fund", D("50000.00"), D("12500.00")),
        ("Holiday fund", D("15000.00"), D("6000.00")),
    ),
)

USA = SamplePack(
    country="US",
    currency="USD",
    tag="usa",
    main_account="Chase Checking",
    cash_account="Cash",
    accounts=(
        ("Chase Checking", "bank", D("4820.50")),
        ("Cash", "cash", D("120.00")),
        ("Venmo", "wallet", D("85.40")),
        ("Chase Sapphire", "credit", D("-640.25")),
        ("Ally Savings", "bank", D("9200.00")),
    ),
    transactions=(
        ("expense", "Chase Checking", "Food", D("42.50"), 1, "Dinner", "Chipotle"),
        ("expense", "Cash", "Transport", D("6.00"), 1, "Bus fare", None),
        ("expense", "Venmo", "Shopping", D("96.40"), 2, "Groceries", "Trader Joe's"),
        ("expense", "Chase Checking", "Bills", D("118.30"), 3, "Electric bill", "Con Edison"),
        ("income", "Chase Checking", "Salary", D("3800.00"), 5, "Paycheck", "Employer"),
        ("expense", "Chase Sapphire", "Shopping", D("54.99"), 4, "Online order", "Amazon"),
        ("expense", "Chase Checking", "Food", D("14.80"), 0, "Coffee + bagel", "Dunkin'"),
        ("expense", "Venmo", "Transport", D("22.00"), 0, "Lyft ride", "Lyft"),
        ("expense", "Chase Checking", "Bills", D("85.00"), 6, "Phone plan", "Verizon"),
    ),
    atm=D("100.00"),
    friends=(
        Friend("Emily Carter", "emily.sample@example.com", "+15555550100"),
        Friend("Jake Miller", "jake.sample@example.com", "+15555550101"),
        Friend("Uncle Dave"),
        Friend("Sophia Nguyen", "sophia.sample@example.com"),
        Friend("Olivia Brown", "olivia.sample@example.com", "+15555550103"),
        Friend("Ethan Davis"),
        Friend("Marcus Johnson", None, "+15555550105"),
    ),
    bills=(
        Bill("Dinner at Olive Garden", "Olive Garden", "Food", D("120.00"), 3, ("Emily Carter", "Jake Miller", "Sophia Nguyen")),
        Bill("Groceries", "Costco", "Shopping", D("96.00"), 2, ("Emily Carter", "Jake Miller", "Olivia Brown")),
        Bill("Birthday cake", "Whole Foods", "Food", D("48.00"), 1, ("Emily Carter", "Jake Miller", "Olivia Brown", "Ethan Davis")),
        Bill("Uber to the airport", "Uber", "Transport", D("60.00"), 0, ("Jake Miller", "Marcus Johnson")),
    ),
    paybacks=(
        (0, "Emily Carter", D("20.00"), "Venmo"),
        (1, "Olivia Brown", None, "Cash"),
    ),
    i_owe=("Jake Miller", D("15.00"), "Lyft share"),
    trip="Lake Tahoe trip",
    trip_members=("Emily Carter", "Jake Miller"),
    budgets=(("Food", D("600.00")), ("Transport", D("200.00"))),
    goals=(
        ("Emergency fund", D("15000.00"), D("4500.00")),
        ("Vacation fund", D("3000.00"), D("1200.00")),
    ),
)

PACKS: dict[str, SamplePack] = {pack.country: pack for pack in (PAKISTAN, UAE, USA)}
