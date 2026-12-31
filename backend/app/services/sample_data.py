"""Country-scoped sample ledger packs (Pakistan, United Arab Emirates, United States)."""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from uuid import UUID

from sqlalchemy import delete, func, or_, select, update
from sqlalchemy.orm import Session

from app.core.countries import country_of, currency_for
from app.models.account import Account
from app.models.budget import Budget, SavingsGoal
from app.models.category import Category
from app.models.group import ExpenseGroup, ExpenseGroupMember
from app.models.iou import Iou, IouSettlement
from app.models.person import Person
from app.models.recurring import RecurringRule
from app.models.settings import UserSettings
from app.models.split import TransactionSplit
from app.models.transaction import Transaction
from app.models.user import User
from app.schemas.onboarding import OnboardingStatus
from app.services.auth import AuthError
from app.services.gaps import get_or_create_settings
from app.services.sample_packs import PACKS, Bill, SamplePack

SUPPORTED_SAMPLE_COUNTRIES = set(PACKS)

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
    # One round trip: the settings row plus both counts (the database is a long way off).
    row = db.execute(
        select(
            UserSettings,
            select(func.count()).select_from(Account).where(Account.user_id == user.id).scalar_subquery(),
            select(func.count()).select_from(Transaction).where(Transaction.user_id == user.id).scalar_subquery(),
        ).where(UserSettings.user_id == user.id)
    ).first()
    if row is None:
        settings = get_or_create_settings(db, user)
        account_count = txn_count = 0
    else:
        settings, account_count, txn_count = row[0], row[1] or 0, row[2] or 0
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


def populate_sample_data(db: Session, user: User, country_code: str | None = None) -> OnboardingStatus:
    """Load the sample pack for the profile's own country (one profile, one currency)."""
    home = user.country_code
    code = (country_code or home).strip().upper()
    if code not in SUPPORTED_SAMPLE_COUNTRIES:
        raise AuthError(
            f"Sample pack for '{code}' is not available. Supported: {', '.join(sorted(SUPPORTED_SAMPLE_COUNTRIES))}",
            status_code=400,
        )
    if code != home:
        raise AuthError(
            f"This profile is set to {country_of(home).name} ({currency_for(home)}), "
            f"so only its {currency_for(home)} sample data can be loaded.",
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

    _populate_pack(db, user, PACKS[code])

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
    """Set-based on purpose: the database is a long way off, so every statement is a round trip."""

    def mine(model, owner) -> list:
        rows = [owner == user_id]
        if sample_only:
            rows.append(model.is_sample.is_(True))
        return rows

    def run(statement) -> None:
        db.execute(statement.execution_options(synchronize_session=False))

    txns = select(Transaction.id).where(*mine(Transaction, Transaction.user_id))
    run(delete(TransactionSplit).where(TransactionSplit.transaction_id.in_(txns)))
    run(delete(Transaction).where(*mine(Transaction, Transaction.user_id)))

    groups = select(ExpenseGroup.id).where(*mine(ExpenseGroup, ExpenseGroup.created_by))
    run(delete(ExpenseGroupMember).where(ExpenseGroupMember.group_id.in_(groups)))
    run(delete(ExpenseGroup).where(*mine(ExpenseGroup, ExpenseGroup.created_by)))

    ious = select(Iou.id).where(*mine(Iou, Iou.owner_user_id))
    run(delete(IouSettlement).where(IouSettlement.iou_id.in_(ious)))
    run(delete(Iou).where(*mine(Iou, Iou.owner_user_id)))

    # Recurring rules are user-owned (not sample-flagged); leave them when clearing sample only.
    if not sample_only:
        run(delete(RecurringRule).where(RecurringRule.user_id == user_id))
    run(delete(Person).where(*mine(Person, Person.owner_user_id)))
    run(delete(Budget).where(*mine(Budget, Budget.user_id)))
    run(delete(SavingsGoal).where(*mine(SavingsGoal, SavingsGoal.user_id)))

    if sample_only:
        # A sample account or category that real entries still use stays, as an ordinary one.
        kept = select(Transaction.account_id).where(Transaction.user_id == user_id)
        moved = select(Transaction.transfer_account_id).where(
            Transaction.user_id == user_id, Transaction.transfer_account_id.is_not(None)
        )
        run(
            update(Account)
            .where(*mine(Account, Account.user_id), or_(Account.id.in_(kept), Account.id.in_(moved)))
            .values(is_sample=False)
        )
        used = select(Transaction.category_id).where(
            Transaction.user_id == user_id, Transaction.category_id.is_not(None)
        )
        run(update(Category).where(*mine(Category, Category.user_id), Category.id.in_(used)).values(is_sample=False))
    run(delete(Account).where(*mine(Account, Account.user_id)))
    run(delete(Category).where(*mine(Category, Category.user_id)))
    db.flush()


def _populate_pack(db: Session, user: User, pack: SamplePack) -> None:
    today = date.today()
    cur = pack.currency
    categories = {
        name: Category(user_id=user.id, name=name, kind=kind, icon=icon, is_sample=True)
        for name, kind, icon in pack.categories
    }
    for cat in categories.values():
        db.add(cat)
    db.flush()

    accounts: dict[str, Account] = {}
    for name, account_type, balance in pack.accounts:
        acc = Account(
            user_id=user.id,
            name=name,
            account_type=account_type,
            currency_code=cur,
            balance=balance,
            is_sample=True,
        )
        db.add(acc)
        accounts[name] = acc
    db.flush()
    main = accounts[pack.main_account]
    cash = accounts[pack.cash_account]

    for txn_type, account_name, category_name, amount, days_ago, note, merchant in pack.transactions:
        db.add(
            Transaction(
                user_id=user.id,
                account_id=accounts[account_name].id,
                category_id=categories[category_name].id,
                txn_type=txn_type,
                amount=amount,
                currency_code=cur,
                occurred_on=today - timedelta(days=days_ago),
                note=note,
                merchant=merchant,
                tags=f"sample,{pack.tag}",
                is_sample=True,
            )
        )

    # Cash withdrawal between two of the user's own accounts.
    main.balance = Decimal(main.balance) - pack.atm
    cash.balance = Decimal(cash.balance) + pack.atm
    db.add(
        Transaction(
            user_id=user.id,
            account_id=main.id,
            transfer_account_id=cash.id,
            txn_type="transfer",
            amount=pack.atm,
            currency_code=cur,
            occurred_on=today,
            note="ATM cash",
            tags=f"sample,{pack.tag},transfer",
            is_sample=True,
        )
    )

    people: dict[str, Person] = {}
    for friend in pack.friends:
        person = Person(
            owner_user_id=user.id,
            display_name=friend.name,
            email=friend.email,
            phone=friend.phone,
            status="name_only",
            is_sample=True,
        )
        people[friend.name] = person
    db.add_all(people.values())
    db.flush()

    def shared_expense(bill: Bill) -> dict[str, Iou]:
        """A bill you paid and split equally. Each friend gets an IOU linked to it."""
        friends = [people[name] for name in bill.friends]
        when = datetime.now(timezone.utc) - timedelta(days=bill.days_ago)
        txn = Transaction(
            user_id=user.id,
            account_id=main.id,
            category_id=categories[bill.category].id,
            txn_type="expense",
            amount=bill.total,
            currency_code=cur,
            occurred_on=today - timedelta(days=bill.days_ago),
            note=bill.note,
            merchant=bill.merchant,
            tags="sample,split",
            is_sample=True,
        )
        db.add(txn)
        db.flush()
        count = len(friends) + 1
        share = (bill.total / count).quantize(Decimal("0.01"))
        mine = bill.total - share * (count - 1)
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
                currency_code=cur,
                note=bill.note,
                status="open",
                is_sample=True,
                created_at=when,
            )
            db.add(iou)
            made[friend.display_name] = iou
        db.flush()
        return made

    made_bills = [shared_expense(bill) for bill in pack.bills]

    # Some friends have paid back part (or all) of what they owed.
    for bill_index, friend_name, paid, note in pack.paybacks:
        iou = made_bills[bill_index][friend_name]
        paid_amount = Decimal(iou.amount) if paid is None else paid
        db.add(IouSettlement(iou_id=iou.id, amount=paid_amount, note=note))
        iou.remaining_amount = Decimal(iou.amount) - paid_amount
        if iou.remaining_amount == 0:
            iou.status = "settled"

    owe_to, owe_amount, owe_note = pack.i_owe
    db.add(
        Iou(
            owner_user_id=user.id,
            person_id=people[owe_to].id,
            direction="i_owe",
            amount=owe_amount,
            remaining_amount=owe_amount,
            currency_code=cur,
            note=owe_note,
            status="open",
            is_sample=True,
        )
    )

    trip = ExpenseGroup(
        name=pack.trip,
        group_type="trip",
        created_by=user.id,
        status="active",
        is_sample=True,
    )
    db.add(trip)
    db.flush()
    db.add(ExpenseGroupMember(group_id=trip.id, user_id=user.id, role="owner"))
    for member in pack.trip_members:
        db.add(ExpenseGroupMember(group_id=trip.id, person_id=people[member].id, role="member"))

    for category_name, limit in pack.budgets:
        db.add(
            Budget(
                user_id=user.id,
                category_id=categories[category_name].id,
                year=today.year,
                month=today.month,
                limit_amount=limit,
                currency_code=cur,
                is_sample=True,
            )
        )
    for name, target, current in pack.goals:
        db.add(
            SavingsGoal(
                user_id=user.id,
                name=name,
                target_amount=target,
                current_amount=current,
                currency_code=cur,
                is_sample=True,
            )
        )
    db.flush()
