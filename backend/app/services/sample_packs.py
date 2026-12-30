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


def _spend(account: str, category: str, note: str, merchant: str | None, *when: tuple[int, str]):
    """The same kind of expense on several days, one row for each."""
    return tuple(("expense", account, category, D(amount), days, note, merchant) for days, amount in when)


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


# The rest of the month: (account, category, note, merchant, (days ago, amount), ...)
PK_MONTH = (
    *_spend("HBL Current", "Bills", "House rent", "Landlord", (27, "45000.00")),
    *_spend("HBL Current", "Bills", "Internet", "Nayatel", (22, "4500.00")),
    *_spend("JazzCash", "Bills", "Gas bill", "SSGC", (18, "1850.00")),
    *_spend("JazzCash", "Bills", "Mobile package", "Jazz", (12, "1500.00")),
    *_spend("SadaPay", "Shopping", "Groceries", "Imtiaz", (27, "6450.00"), (20, "3980.00"), (13, "5120.00"), (7, "2760.00")),
    *_spend("Cash", "Shopping", "Fruit and vegetables", None, (24, "850.00"), (17, "720.00"), (10, "940.00"), (5, "680.00")),
    *_spend("Meezan Credit", "Shopping", "Clothes", "Khaadi", (15, "7900.00")),
    *_spend("HBL Current", "Food", "Lunch", "Savour Foods", (26, "1150.00"), (19, "890.00"), (11, "1320.00"), (4, "760.00")),
    *_spend("Cash", "Food", "Chai and snacks", None, (29, "220.00"), (23, "180.00"), (16, "260.00"), (9, "200.00"), (2, "240.00")),
    *_spend("SadaPay", "Food", "Food delivery", "Foodpanda", (21, "1650.00"), (14, "1280.00"), (6, "1490.00")),
    *_spend("Cash", "Transport", "Rickshaw", None, (25, "300.00"), (18, "250.00"), (10, "350.00"), (4, "280.00")),
    *_spend("JazzCash", "Transport", "Ride", "Careem", (28, "520.00"), (20, "430.00"), (8, "610.00")),
    *_spend("HBL Current", "Transport", "Petrol", "PSO", (22, "1200.00"), (9, "1100.00")),
    *_spend("Cash", "Health", "Medicines", "D.Watson", (19, "1350.00")),
    *_spend("HBL Current", "Health", "Doctor visit", "Shifa Hospital", (8, "2500.00")),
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
        *PK_MONTH,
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

# The rest of the month: (account, category, note, merchant, (days ago, amount), ...)
AE_MONTH = (
    *_spend("Emirates NBD Current", "Bills", "Rent", "Landlord", (27, "6500.00")),
    *_spend("Emirates NBD Current", "Bills", "Home internet", "du", (22, "389.00")),
    *_spend("Mashreq Neo", "Shopping", "Groceries", "Carrefour", (27, "312.00"), (20, "186.00"), (13, "247.00"), (7, "158.00")),
    *_spend("Cash", "Shopping", "Corner shop", None, (24, "32.00"), (17, "28.00"), (10, "41.00"), (5, "24.00")),
    *_spend("ADCB Credit Card", "Shopping", "Clothes", "Max", (15, "420.00")),
    *_spend("Emirates NBD Current", "Food", "Lunch", "Operation Falafel", (26, "48.00"), (19, "39.00"), (11, "56.00"), (4, "42.00")),
    *_spend("Cash", "Food", "Karak and snacks", None, (29, "12.00"), (23, "9.00"), (16, "15.00"), (9, "11.00"), (2, "10.00")),
    *_spend("Careem Pay", "Food", "Food delivery", "Talabat", (21, "92.00"), (14, "74.00"), (6, "83.00")),
    *_spend("Cash", "Transport", "Nol top-up", "RTA Nol", (25, "20.00"), (18, "25.00"), (10, "20.00"), (4, "15.00")),
    *_spend("Careem Pay", "Transport", "Ride", "Careem", (28, "34.00"), (20, "29.00"), (8, "41.00")),
    *_spend("Emirates NBD Current", "Transport", "Petrol", "ENOC", (22, "95.00"), (9, "88.00")),
    *_spend("Mashreq Neo", "Health", "Pharmacy", "Life Pharmacy", (19, "76.00")),
    *_spend("Emirates NBD Current", "Health", "Doctor visit", "Aster Clinic", (8, "220.00")),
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
        *AE_MONTH,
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

# The rest of the month: (account, category, note, merchant, (days ago, amount), ...)
US_MONTH = (
    *_spend("Chase Checking", "Bills", "Rent", "Landlord", (27, "1650.00")),
    *_spend("Chase Checking", "Bills", "Internet", "Spectrum", (22, "65.00")),
    *_spend("Chase Checking", "Bills", "Gas bill", "National Grid", (18, "48.20")),
    *_spend("Chase Checking", "Shopping", "Groceries", "Trader Joe's", (27, "112.35"), (20, "68.90"), (13, "94.15"), (7, "57.60")),
    *_spend("Cash", "Shopping", "Corner store", None, (24, "9.50"), (17, "7.25"), (10, "11.00"), (5, "6.75")),
    *_spend("Chase Sapphire", "Shopping", "Household things", "Target", (15, "86.45")),
    *_spend("Chase Sapphire", "Food", "Lunch", "Sweetgreen", (26, "16.40"), (19, "14.95"), (11, "18.20"), (4, "15.60")),
    *_spend("Cash", "Food", "Coffee", None, (29, "5.00"), (23, "4.50"), (16, "6.00"), (9, "5.25"), (2, "4.75")),
    *_spend("Chase Sapphire", "Food", "Food delivery", "DoorDash", (21, "34.80"), (14, "28.50"), (6, "31.20")),
    *_spend("Cash", "Transport", "Bus fare", None, (25, "6.00"), (18, "6.00"), (10, "6.00"), (4, "6.00")),
    *_spend("Venmo", "Transport", "Ride", "Lyft", (28, "18.40"), (8, "21.75")),
    *_spend("Chase Checking", "Transport", "Gas", "Shell", (22, "42.00"), (9, "38.50")),
    *_spend("Chase Sapphire", "Health", "Pharmacy", "CVS", (19, "23.80")),
    *_spend("Chase Checking", "Health", "Doctor co-pay", "City Clinic", (8, "40.00")),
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
        ("income", "Chase Checking", "Salary", D("3800.00"), 19, "Paycheck", "Employer"),
        *US_MONTH,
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
    budgets=(("Food", D("600.00")), ("Transport", D("300.00"))),
    goals=(
        ("Emergency fund", D("15000.00"), D("4500.00")),
        ("Vacation fund", D("3000.00"), D("1200.00")),
    ),
)

PACKS: dict[str, SamplePack] = {pack.country: pack for pack in (PAKISTAN, UAE, USA)}
