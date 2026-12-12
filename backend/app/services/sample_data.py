"""Country-scoped sample ledger packs (Pakistan first)."""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from uuid import UUID

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app.models.account import Account
from app.models.budget import Budget, SavingsGoal
from app.models.category import Category
from app.models.group import ExpenseGroup, ExpenseGroupMember
from app.models.iou import Iou, IouSettlement
from app.models.person import Person
from app.models.recurring import RecurringRule
from app.models.split import TransactionSplit
from app.models.transaction import Transaction
from app.models.user import User
from app.schemas.onboarding import OnboardingStatus
from app.services.auth import AuthError
from app.services.gaps import get_or_create_settings

SUPPORTED_SAMPLE_COUNTRIES = {"PK"}

SAMPLE_LOCK_MESSAGE = (
    "Clear sample data first, then you can add or edit. "
    "Sample data is for exploring only."
)


def assert_ledger_writable(db: Session, user: User) -> None:
    """Block mutations while Pakistan (or other) sample pack is active."""
    settings = get_or_create_settings(db, user)
    if settings.sample_data_active:
        raise AuthError(SAMPLE_LOCK_MESSAGE, status_code=409)


def onboarding_status(db: Session, user: User) -> OnboardingStatus:
    settings = get_or_create_settings(db, user)
    account_count = db.scalar(
        select(func.count()).select_from(Account).where(Account.user_id == user.id)
    ) or 0
    txn_count = db.scalar(
        select(func.count()).select_from(Transaction).where(Transaction.user_id == user.id)
    ) or 0
    return OnboardingStatus(
        tutorial_completed=settings.tutorial_completed,
        sample_data_active=settings.sample_data_active,
        sample_country_code=settings.sample_country_code,
        has_accounts=account_count > 0,
        has_transactions=txn_count > 0,
        is_empty=account_count == 0 and txn_count == 0,
        show_sample_clear_prompt=settings.sample_data_active,
    )


def complete_tutorial(db: Session, user: User) -> OnboardingStatus:
    settings = get_or_create_settings(db, user)
    settings.tutorial_completed = True
    db.commit()
    return onboarding_status(db, user)


def reset_to_first_login(db: Session, user: User) -> OnboardingStatus:
    """Wipe this user's ledger and return them to empty first-login state."""
    _purge_user_ledger(db, user.id, sample_only=False)
    settings = get_or_create_settings(db, user)
    settings.tutorial_completed = False
    settings.sample_data_active = False
    settings.sample_country_code = None
    db.commit()
    return onboarding_status(db, user)


def populate_sample_data(db: Session, user: User, country_code: str = "PK") -> OnboardingStatus:
    code = country_code.strip().upper()
    if code not in SUPPORTED_SAMPLE_COUNTRIES:
        raise AuthError(
            f"Sample pack for '{code}' is not available yet. Supported: {', '.join(sorted(SUPPORTED_SAMPLE_COUNTRIES))}",
            status_code=400,
        )
    settings = get_or_create_settings(db, user)
    if settings.sample_data_active:
        raise AuthError("Sample data is already active. Clear it first.", status_code=409)

    status = onboarding_status(db, user)
    if not status.is_empty:
        raise AuthError(
            "Your ledger already has data. Clear it or use Reset to first login before loading sample data.",
            status_code=409,
        )

    # Empty ledger — still purge leftovers (settings-only edge cases) for a clean pack.
    _purge_user_ledger(db, user.id, sample_only=False)

    if code == "PK":
        _populate_pakistan(db, user)

    settings.sample_data_active = True
    settings.sample_country_code = code
    settings.tutorial_completed = True
    db.commit()
    return onboarding_status(db, user)


def clear_sample_data(db: Session, user: User) -> OnboardingStatus:
    settings = get_or_create_settings(db, user)
    _purge_user_ledger(db, user.id, sample_only=True)
    settings.sample_data_active = False
    settings.sample_country_code = None
    db.commit()
    return onboarding_status(db, user)


def _purge_user_ledger(db: Session, user_id: UUID, *, sample_only: bool) -> None:
    txn_q = select(Transaction.id).where(Transaction.user_id == user_id)
    if sample_only:
        txn_q = txn_q.where(Transaction.is_sample.is_(True))
    txn_ids = list(db.scalars(txn_q).all())
    if txn_ids:
        db.execute(delete(TransactionSplit).where(TransactionSplit.transaction_id.in_(txn_ids)))
        db.execute(delete(Transaction).where(Transaction.id.in_(txn_ids)))

    group_q = select(ExpenseGroup.id).where(ExpenseGroup.created_by == user_id)
    if sample_only:
        group_q = group_q.where(ExpenseGroup.is_sample.is_(True))
    group_ids = list(db.scalars(group_q).all())
    if group_ids:
        db.execute(delete(ExpenseGroupMember).where(ExpenseGroupMember.group_id.in_(group_ids)))
        db.execute(delete(ExpenseGroup).where(ExpenseGroup.id.in_(group_ids)))

    iou_q = select(Iou.id).where(Iou.owner_user_id == user_id)
    if sample_only:
        iou_q = iou_q.where(Iou.is_sample.is_(True))
    iou_ids = list(db.scalars(iou_q).all())
    if iou_ids:
        db.execute(delete(IouSettlement).where(IouSettlement.iou_id.in_(iou_ids)))
        db.execute(delete(Iou).where(Iou.id.in_(iou_ids)))

    person_q = delete(Person).where(Person.owner_user_id == user_id)
    budget_q = delete(Budget).where(Budget.user_id == user_id)
    savings_q = delete(SavingsGoal).where(SavingsGoal.user_id == user_id)
    recurring_q = delete(RecurringRule).where(RecurringRule.user_id == user_id)
    account_q = delete(Account).where(Account.user_id == user_id)
    category_q = delete(Category).where(Category.user_id == user_id)
    if sample_only:
        person_q = person_q.where(Person.is_sample.is_(True))
        budget_q = budget_q.where(Budget.is_sample.is_(True))
        savings_q = savings_q.where(SavingsGoal.is_sample.is_(True))
        # Keep sample accounts that still have real txns; demote them.
        remaining = db.scalars(
            select(Account).where(Account.user_id == user_id, Account.is_sample.is_(True))
        ).all()
        for acc in remaining:
            still = db.scalar(
                select(func.count()).select_from(Transaction).where(Transaction.account_id == acc.id)
            )
            if still:
                acc.is_sample = False
            else:
                db.delete(acc)
        category_q = category_q.where(Category.is_sample.is_(True))
        # Only delete sample categories not referenced by remaining txns
        sample_cats = db.scalars(
            select(Category).where(Category.user_id == user_id, Category.is_sample.is_(True))
        ).all()
        for cat in sample_cats:
            used = db.scalar(
                select(func.count()).select_from(Transaction).where(Transaction.category_id == cat.id)
            )
            if used:
                cat.is_sample = False
            else:
                db.delete(cat)
        db.execute(person_q)
        db.execute(budget_q)
        db.execute(savings_q)
        # Recurring rules are user-owned (not sample-flagged); leave them when clearing sample only.
    else:
        db.execute(recurring_q)
        db.execute(person_q)
        db.execute(budget_q)
        db.execute(savings_q)
        db.execute(account_q)
        db.execute(category_q)

    db.flush()


def _populate_pakistan(db: Session, user: User) -> None:
    today = date.today()
    categories = {
        name: Category(user_id=user.id, name=name, kind=kind, icon=icon, is_sample=True)
        for name, kind, icon in [
            ("Food", "expense", "restaurant"),
            ("Transport", "expense", "directions_bus"),
            ("Shopping", "expense", "shopping_bag"),
            ("Bills", "expense", "receipt_long"),
            ("Health", "expense", "medical_services"),
            ("Salary", "income", "payments"),
            ("Freelance", "income", "work"),
        ]
    }
    for cat in categories.values():
        db.add(cat)
    db.flush()

    accounts_spec = [
        ("HBL Current", "bank", Decimal("185000.00")),
        ("Cash", "cash", Decimal("12500.00")),
        ("SadaPay", "wallet", Decimal("8400.00")),
        ("Meezan Credit", "credit", Decimal("-22000.00")),
        ("JazzCash", "wallet", Decimal("3200.00")),
    ]
    accounts: dict[str, Account] = {}
    for name, account_type, balance in accounts_spec:
        acc = Account(
            user_id=user.id,
            name=name,
            account_type=account_type,
            currency_code="PKR",
            balance=balance,
            is_sample=True,
        )
        db.add(acc)
        accounts[name] = acc
    db.flush()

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
                tags="sample,pakistan",
                is_sample=True,
            )
        )

    # Transfer ATM cash
    amount = Decimal("5000.00")
    accounts["HBL Current"].balance = Decimal(accounts["HBL Current"].balance) - amount
    accounts["Cash"].balance = Decimal(accounts["Cash"].balance) + amount
    db.add(
        Transaction(
            user_id=user.id,
            account_id=accounts["HBL Current"].id,
            transfer_account_id=accounts["Cash"].id,
            txn_type="transfer",
            amount=amount,
            currency_code="PKR",
            occurred_on=today,
            note="ATM cash",
            tags="sample,pakistan,transfer",
            is_sample=True,
        )
    )

    sara = Person(
        owner_user_id=user.id,
        display_name="Sara Khan",
        email="sara.sample@example.com",
        phone="+923001112200",
        status="name_only",
        is_sample=True,
    )
    ali = Person(
        owner_user_id=user.id,
        display_name="Ali Raza",
        email="ali.sample@example.com",
        phone="+923001112201",
        status="name_only",
        is_sample=True,
    )
    uncle = Person(
        owner_user_id=user.id,
        display_name="Uncle Bilal",
        status="name_only",
        is_sample=True,
    )
    hamza = Person(
        owner_user_id=user.id,
        display_name="Hamza Sheikh",
        email="hamza.sample@example.com",
        status="name_only",
        is_sample=True,
    )
    ayesha = Person(
        owner_user_id=user.id,
        display_name="Ayesha Malik",
        email="ayesha.sample@example.com",
        phone="+923001112203",
        status="name_only",
        is_sample=True,
    )
    zainab = Person(owner_user_id=user.id, display_name="Zainab Noor", status="name_only", is_sample=True)
    hassan = Person(
        owner_user_id=user.id,
        display_name="Hassan Iqbal",
        phone="+923001112205",
        status="name_only",
        is_sample=True,
    )
    db.add_all([sara, ali, uncle, hamza, ayesha, zainab, hassan])
    db.flush()

    def shared_expense(
        note: str, merchant: str, category: str, total: Decimal, days_ago: int, friends: list[Person]
    ) -> dict[str, Iou]:
        """A bill you paid and split equally. Each friend gets an IOU linked to it."""
        when = datetime.now(timezone.utc) - timedelta(days=days_ago)
        txn = Transaction(
            user_id=user.id,
            account_id=accounts["HBL Current"].id,
            category_id=categories[category].id,
            txn_type="expense",
            amount=total,
            currency_code="PKR",
            occurred_on=today - timedelta(days=days_ago),
            note=note,
            merchant=merchant,
            tags="sample,split",
            is_sample=True,
        )
        db.add(txn)
        db.flush()
        count = len(friends) + 1
        share = (total / count).quantize(Decimal("0.01"))
        mine = total - share * (count - 1)
        db.add(
            TransactionSplit(
                transaction_id=txn.id, person_id=None, user_id=user.id, share_type="equal", shares=1, amount=mine
            )
        )
        made: dict[str, Iou] = {}
        for friend in friends:
            db.add(
                TransactionSplit(
                    transaction_id=txn.id, person_id=friend.id, share_type="equal", shares=1, amount=share
                )
            )
            iou = Iou(
                owner_user_id=user.id,
                person_id=friend.id,
                transaction_id=txn.id,
                direction="they_owe",
                amount=share,
                remaining_amount=share,
                note=note,
                status="open",
                is_sample=True,
                created_at=when,
            )
            db.add(iou)
            made[friend.display_name] = iou
        db.flush()
        return made

    # Four shared bills. Sara is in three, Ali in all four, Hamza and Hassan in one each.
    dinner = shared_expense("Dinner at Kaybees", "Kaybees", "Food", Decimal("6000.00"), 3, [sara, ali, hamza])
    groceries = shared_expense("Groceries", "Imtiaz", "Shopping", Decimal("4800.00"), 2, [sara, ali, ayesha])
    shared_expense("Birthday cake", "Bread & Beyond", "Food", Decimal("2400.00"), 1, [sara, ali, ayesha, zainab])
    shared_expense("Uber to airport", "Careem", "Transport", Decimal("1500.00"), 0, [ali, hassan])

    # Sara paid back part of the dinner; Ayesha cleared her grocery share.
    sara_dinner = dinner["Sara Khan"]
    sara_dinner.remaining_amount = Decimal("500.00")
    db.add(IouSettlement(iou_id=sara_dinner.id, amount=Decimal("1000.00"), note="JazzCash"))
    ayesha_groceries = groceries["Ayesha Malik"]
    db.add(IouSettlement(iou_id=ayesha_groceries.id, amount=ayesha_groceries.amount, note="Cash"))
    ayesha_groceries.remaining_amount = Decimal("0.00")
    ayesha_groceries.status = "settled"

    db.add(
        Iou(
            owner_user_id=user.id,
            person_id=ali.id,
            direction="i_owe",
            amount=Decimal("800.00"),
            remaining_amount=Decimal("800.00"),
            note="Careem share",
            status="open",
            is_sample=True,
        )
    )

    trip = ExpenseGroup(
        name="Murree trip",
        group_type="trip",
        created_by=user.id,
        status="active",
        is_sample=True,
    )
    db.add(trip)
    db.flush()
    db.add(ExpenseGroupMember(group_id=trip.id, user_id=user.id, role="owner"))
    db.add(ExpenseGroupMember(group_id=trip.id, person_id=sara.id, role="member"))
    db.add(ExpenseGroupMember(group_id=trip.id, person_id=ali.id, role="member"))

    db.add(
        Budget(
            user_id=user.id,
            category_id=categories["Food"].id,
            year=today.year,
            month=today.month,
            limit_amount=Decimal("25000.00"),
            is_sample=True,
        )
    )
    db.add(
        Budget(
            user_id=user.id,
            category_id=categories["Transport"].id,
            year=today.year,
            month=today.month,
            limit_amount=Decimal("8000.00"),
            is_sample=True,
        )
    )
    db.add(
        SavingsGoal(
            user_id=user.id,
            name="Emergency fund",
            target_amount=Decimal("500000.00"),
            current_amount=Decimal("125000.00"),
            is_sample=True,
        )
    )
    db.add(
        SavingsGoal(
            user_id=user.id,
            name="Umrah savings",
            target_amount=Decimal("400000.00"),
            current_amount=Decimal("95000.00"),
            is_sample=True,
        )
    )
    db.flush()
