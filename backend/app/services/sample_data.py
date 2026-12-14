"""Country-scoped sample ledger packs (Pakistan, United Arab Emirates, United States)."""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from uuid import UUID

from sqlalchemy import delete, func, select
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
