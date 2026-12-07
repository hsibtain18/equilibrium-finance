"""Seed Neon/local DB with demo users + ledger sample data. Idempotent.

Usage (from backend/):
  .venv/bin/python scripts/seed.py
"""

from __future__ import annotations

import sys
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sqlalchemy import func, select

from app.core.security import hash_password
from app.db.session import SessionLocal
from app.models.account import Account
from app.models.budget import Budget, SavingsGoal
from app.models.category import Category
from app.models.group import ExpenseGroup, ExpenseGroupMember
from app.models.iou import Iou
from app.models.person import Person
from app.models.transaction import Transaction
from app.models.user import User

DEMO_USERS = [
    {
        "email": "demo@equilibrium.finance",
        "password": "EquilibriumDemo1!",
        "full_name": "Demo User",
    },
    {
        "email": "sara@equilibrium.finance",
        "password": "EquilibriumDemo1!",
        "full_name": "Sara Khan",
    },
    {
        "email": "ali@equilibrium.finance",
        "password": "EquilibriumDemo1!",
        "full_name": "Ali Raza",
    },
]

CATEGORIES = [
    ("Food", "expense", "restaurant"),
    ("Transport", "expense", "directions_bus"),
    ("Shopping", "expense", "shopping_bag"),
    ("Bills", "expense", "receipt_long"),
    ("Health", "expense", "medical_services"),
    ("Salary", "income", "payments"),
    ("Freelance", "income", "work"),
]

ACCOUNTS = [
    ("HBL Current", "bank", Decimal("185000.00")),
    ("Cash", "cash", Decimal("12500.00")),
    ("SadaPay", "wallet", Decimal("8400.00")),
    ("Meezan Credit", "credit", Decimal("-22000.00")),
    ("JazzCash", "wallet", Decimal("3200.00")),
]


def ensure_user(db, row: dict) -> User:
    email = row["email"].lower()
    user = db.scalar(select(User).where(User.email == email))
    if user is None:
        user = User(
            email=email,
            password_hash=hash_password(row["password"]),
            full_name=row["full_name"],
        )
        db.add(user)
        db.flush()
    return user


def ensure_categories(db, user: User) -> dict[str, Category]:
    by_name: dict[str, Category] = {}
    for name, kind, icon in CATEGORIES:
        cat = db.scalar(
            select(Category).where(Category.user_id == user.id, Category.name == name)
        )
        if cat is None:
            cat = Category(user_id=user.id, name=name, kind=kind, icon=icon)
            db.add(cat)
            db.flush()
        by_name[name] = cat
    return by_name


def ensure_accounts(db, user: User) -> dict[str, Account]:
    by_name: dict[str, Account] = {}
    for name, account_type, balance in ACCOUNTS:
        acc = db.scalar(
            select(Account).where(Account.user_id == user.id, Account.name == name)
        )
        if acc is None:
            acc = Account(
                user_id=user.id,
                name=name,
                account_type=account_type,
                currency_code="PKR",
                balance=balance,
            )
            db.add(acc)
            db.flush()
        by_name[name] = acc
    return by_name


def ensure_transactions(
    db,
    user: User,
    accounts: dict[str, Account],
    categories: dict[str, Category],
) -> int:
    existing = db.scalar(
        select(func.count()).select_from(Transaction).where(Transaction.user_id == user.id)
    )
    if existing and existing > 0:
        return 0

    today = date.today()
    samples = [
        ("expense", "HBL Current", "Food", Decimal("2450.00"), today - timedelta(days=1), "Dinner", "Kaybees"),
        ("expense", "Cash", "Transport", Decimal("350.00"), today - timedelta(days=1), "Rickshaw", None),
        ("expense", "SadaPay", "Shopping", Decimal("1890.00"), today - timedelta(days=2), "Groceries", "Imtiaz"),
        ("expense", "HBL Current", "Bills", Decimal("6200.00"), today - timedelta(days=3), "Electricity", "KE"),
        ("income", "HBL Current", "Salary", Decimal("250000.00"), today - timedelta(days=5), "Monthly salary", "Employer"),
        ("expense", "Meezan Credit", "Shopping", Decimal("4500.00"), today - timedelta(days=4), "Online order", "Daraz"),
        ("expense", "HBL Current", "Food", Decimal("980.00"), today, "Coffee + brunch", "Second Cup"),
        ("expense", "JazzCash", "Transport", Decimal("180.00"), today, "Careem top-up", "Careem"),
    ]
    for txn_type, account_name, category_name, amount, occurred_on, note, merchant in samples:
        db.add(
            Transaction(
                user_id=user.id,
                account_id=accounts[account_name].id,
                category_id=categories[category_name].id,
                txn_type=txn_type,
                amount=amount,
                currency_code="PKR",
                occurred_on=occurred_on,
                note=note,
                merchant=merchant,
            )
        )
    return len(samples)


def ensure_v1_social(db, demo: User, sara: User, ali: User, categories: dict[str, Category], accounts: dict[str, Account]) -> None:
    def ensure_person(name: str, email: str | None, phone: str | None, status: str, linked: User | None) -> Person:
        q = select(Person).where(Person.owner_user_id == demo.id, Person.display_name == name)
        person = db.scalar(q)
        if person is None:
            person = Person(
                owner_user_id=demo.id,
                display_name=name,
                email=email,
                phone=phone,
                status=status,
                linked_user_id=linked.id if linked else None,
            )
            db.add(person)
            db.flush()
        return person

    sara_p = ensure_person("Sara Khan", "sara@equilibrium.finance", None, "on_app", sara)
    ali_p = ensure_person("Ali Raza", "ali@equilibrium.finance", None, "on_app", ali)
    ensure_person("Uncle Bilal", None, None, "name_only", None)
    invited = ensure_person("Ayesha Invite", "ayesha@example.com", "+923001112233", "invited", None)

    if not db.scalar(select(func.count()).select_from(Iou).where(Iou.owner_user_id == demo.id)):
        db.add(
            Iou(
                owner_user_id=demo.id,
                person_id=sara_p.id,
                direction="they_owe",
                amount=Decimal("1500.00"),
                remaining_amount=Decimal("1500.00"),
                note="Dinner split",
                status="open",
            )
        )
        db.add(
            Iou(
                owner_user_id=demo.id,
                person_id=ali_p.id,
                direction="i_owe",
                amount=Decimal("800.00"),
                remaining_amount=Decimal("800.00"),
                note="Careem share",
                status="open",
            )
        )

    trip = db.scalar(
        select(ExpenseGroup).where(ExpenseGroup.created_by == demo.id, ExpenseGroup.name == "Murree trip")
    )
    if trip is None:
        trip = ExpenseGroup(name="Murree trip", group_type="trip", created_by=demo.id, status="active")
        db.add(trip)
        db.flush()
        db.add(ExpenseGroupMember(group_id=trip.id, user_id=demo.id, role="owner"))
        db.add(ExpenseGroupMember(group_id=trip.id, person_id=sara_p.id, user_id=sara.id, role="member"))
        db.add(ExpenseGroupMember(group_id=trip.id, person_id=ali_p.id, user_id=ali.id, role="member"))
        db.add(ExpenseGroupMember(group_id=trip.id, person_id=invited.id, role="member"))

    today = date.today()
    if not db.scalar(select(func.count()).select_from(Budget).where(Budget.user_id == demo.id)):
        db.add(
            Budget(
                user_id=demo.id,
                category_id=categories["Food"].id,
                year=today.year,
                month=today.month,
                limit_amount=Decimal("25000.00"),
            )
        )
        db.add(
            Budget(
                user_id=demo.id,
                category_id=categories["Transport"].id,
                year=today.year,
                month=today.month,
                limit_amount=Decimal("8000.00"),
            )
        )

    if not db.scalar(select(func.count()).select_from(SavingsGoal).where(SavingsGoal.user_id == demo.id)):
        db.add(
            SavingsGoal(
                user_id=demo.id,
                name="Emergency fund",
                target_amount=Decimal("500000.00"),
                current_amount=Decimal("125000.00"),
            )
        )
        db.add(
            SavingsGoal(
                user_id=demo.id,
                name="New phone",
                target_amount=Decimal("180000.00"),
                current_amount=Decimal("45000.00"),
            )
        )

    # sample transfer if none
    if not db.scalar(
        select(func.count()).select_from(Transaction).where(
            Transaction.user_id == demo.id, Transaction.txn_type == "transfer"
        )
    ):
        from_acc = accounts["HBL Current"]
        to_acc = accounts["Cash"]
        amount = Decimal("5000.00")
        from_acc.balance = Decimal(from_acc.balance) - amount
        to_acc.balance = Decimal(to_acc.balance) + amount
        db.add(
            Transaction(
                user_id=demo.id,
                account_id=from_acc.id,
                transfer_account_id=to_acc.id,
                txn_type="transfer",
                amount=amount,
                currency_code="PKR",
                occurred_on=today,
                note="ATM cash",
                tags="transfer,cash",
            )
        )


def seed() -> None:
    db = SessionLocal()
    users_created = 0
    txn_created = 0
    try:
        users: dict[str, User] = {}
        demo_categories: dict[str, Category] = {}
        demo_accounts: dict[str, Account] = {}
        for row in DEMO_USERS:
            before = db.scalar(select(User).where(User.email == row["email"].lower()))
            user = ensure_user(db, row)
            users[user.email] = user
            if before is None:
                users_created += 1
            categories = ensure_categories(db, user)
            accounts = ensure_accounts(db, user)
            if user.email == "demo@equilibrium.finance":
                demo_categories = categories
                demo_accounts = accounts
                txn_created += ensure_transactions(db, user, accounts, categories)
            else:
                if not db.scalar(
                    select(func.count()).select_from(Transaction).where(Transaction.user_id == user.id)
                ):
                    db.add(
                        Transaction(
                            user_id=user.id,
                            account_id=accounts["Cash"].id,
                            category_id=categories["Food"].id,
                            txn_type="expense",
                            amount=Decimal("600.00"),
                            currency_code="PKR",
                            occurred_on=date.today(),
                            note="Lunch",
                            merchant=None,
                        )
                    )
                    txn_created += 1

        ensure_v1_social(
            db,
            users["demo@equilibrium.finance"],
            users["sara@equilibrium.finance"],
            users["ali@equilibrium.finance"],
            demo_categories,
            demo_accounts,
        )
        db.commit()
        total_users = db.scalar(select(func.count()).select_from(User)) or 0
        total_accounts = db.scalar(select(func.count()).select_from(Account)) or 0
        total_txns = db.scalar(select(func.count()).select_from(Transaction)) or 0
    finally:
        db.close()

    print(
        "seed complete "
        f"users_created={users_created} txn_created={txn_created} "
        f"users_total={total_users} accounts_total={total_accounts} txns_total={total_txns}"
    )
    print("demo login: demo@equilibrium.finance / EquilibriumDemo1!")


if __name__ == "__main__":
    seed()
