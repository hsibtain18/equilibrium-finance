"""PATCH and DELETE for accounts, categories, budgets, groups, people and IOUs."""

from collections.abc import Callable
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.api.deps import require_ledger_writable
from app.db.session import get_db
from app.models.user import User
from app.schemas.ledger import AccountPublic, CategoryPublic
from app.schemas.manage import AccountUpdate, BudgetUpdate, CategoryUpdate, GroupMembersAdd, GroupUpdate, IouUpdate, PersonUpdate
from app.schemas.v1_extra import BudgetPublic, GroupDetailPublic, IouPublic, PersonPublic
from app.services import manage
from app.services.auth import AuthError
from app.services.gaps import group_detail
from app.services.shared_view import friend_avatars, person_public
from app.services.budgets import list_budgets
from app.services.people import list_ious

router = APIRouter(tags=["manage"])


def _run(action: Callable):
    try:
        return action()
    except AuthError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc


@router.patch("/accounts/{account_id}", response_model=AccountPublic)
def patch_account(
    account_id: UUID,
    payload: AccountUpdate,
    db: Session = Depends(get_db),
    user: User = Depends(require_ledger_writable),
):
    return _run(lambda: AccountPublic.model_validate(manage.update_account(db, user.id, account_id, payload)))


@router.delete("/accounts/{account_id}", status_code=204)
def delete_account(account_id: UUID, db: Session = Depends(get_db), user: User = Depends(require_ledger_writable)):
    _run(lambda: manage.delete_account(db, user.id, account_id))


@router.patch("/categories/{category_id}", response_model=CategoryPublic)
def patch_category(
    category_id: UUID,
    payload: CategoryUpdate,
    db: Session = Depends(get_db),
    user: User = Depends(require_ledger_writable),
):
    return _run(lambda: CategoryPublic.model_validate(manage.update_category(db, user.id, category_id, payload)))


@router.delete("/categories/{category_id}", status_code=204)
def delete_category(category_id: UUID, db: Session = Depends(get_db), user: User = Depends(require_ledger_writable)):
    _run(lambda: manage.delete_category(db, user.id, category_id))


@router.patch("/budgets/{budget_id}", response_model=BudgetPublic)
def patch_budget(
    budget_id: UUID,
    payload: BudgetUpdate,
    db: Session = Depends(get_db),
    user: User = Depends(require_ledger_writable),
):
    budget = _run(lambda: manage.update_budget(db, user.id, budget_id, payload))
    return next(b for b in list_budgets(db, user.id, budget.year, budget.month) if b.id == budget.id)


@router.delete("/budgets/{budget_id}", status_code=204)
def delete_budget(budget_id: UUID, db: Session = Depends(get_db), user: User = Depends(require_ledger_writable)):
    _run(lambda: manage.delete_budget(db, user.id, budget_id))


@router.patch("/groups/{group_id}", response_model=GroupDetailPublic)
def patch_group(
    group_id: UUID,
    payload: GroupUpdate,
    db: Session = Depends(get_db),
    user: User = Depends(require_ledger_writable),
):
    _run(lambda: manage.update_group(db, user.id, group_id, payload))
    return group_detail(db, user.id, group_id)


@router.post("/groups/{group_id}/members", response_model=GroupDetailPublic)
def post_group_members(
    group_id: UUID,
    payload: GroupMembersAdd,
    db: Session = Depends(get_db),
    user: User = Depends(require_ledger_writable),
):
    _run(lambda: manage.add_group_members(db, user.id, group_id, payload.person_ids))
    return group_detail(db, user.id, group_id)


@router.delete("/groups/{group_id}", status_code=204)
def delete_group(group_id: UUID, db: Session = Depends(get_db), user: User = Depends(require_ledger_writable)):
    _run(lambda: manage.delete_group(db, user.id, group_id))


@router.patch("/people/{person_id}", response_model=PersonPublic)
def patch_person(
    person_id: UUID,
    payload: PersonUpdate,
    db: Session = Depends(get_db),
    user: User = Depends(require_ledger_writable),
):
    person = _run(lambda: manage.update_person(db, user.id, person_id, payload))
    return person_public(person, friend_avatars(db, user.id))


@router.delete("/people/{person_id}", status_code=204)
def delete_person(person_id: UUID, db: Session = Depends(get_db), user: User = Depends(require_ledger_writable)):
    _run(lambda: manage.delete_person(db, user.id, person_id))


@router.patch("/ious/{iou_id}", response_model=IouPublic)
def patch_iou(
    iou_id: UUID,
    payload: IouUpdate,
    db: Session = Depends(get_db),
    user: User = Depends(require_ledger_writable),
):
    _run(lambda: manage.update_iou(db, user.id, iou_id, payload))
    return next(i for i in list_ious(db, user.id) if i.id == iou_id)


@router.delete("/ious/{iou_id}", status_code=204)
def delete_iou(iou_id: UUID, db: Session = Depends(get_db), user: User = Depends(require_ledger_writable)):
    _run(lambda: manage.delete_iou(db, user.id, iou_id))
