"""Merchant memory: remember the category/account a user confirmed for a merchant."""

from __future__ import annotations

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.account import Account
from app.models.category import Category
from app.models.merchant_memory import MerchantMemory
from app.schemas.ai import LearnMerchantRequest, MerchantMemoryPublic
from app.services.ai_text import merchant_key
from app.services.auth import AuthError


def _to_public(db: Session, mem: MerchantMemory) -> MerchantMemoryPublic:
    category = db.get(Category, mem.category_id) if mem.category_id else None
    account = db.get(Account, mem.account_id) if mem.account_id else None
    return MerchantMemoryPublic(
        id=mem.id,
        merchant_display=mem.merchant_display,
        category_id=mem.category_id,
        category_name=category.name if category else None,
        account_id=mem.account_id,
        account_name=account.name if account else None,
        use_count=mem.use_count,
        updated_at=mem.updated_at,
    )


def learn_merchant(db: Session, user_id: UUID, payload: LearnMerchantRequest) -> MerchantMemoryPublic:
    key = merchant_key(payload.merchant)
    if not key:
        raise AuthError("Merchant name is required.", status_code=400)
    if payload.category_id is None and payload.account_id is None:
        raise AuthError("Nothing to remember: pass a category or account.", status_code=400)
    if payload.category_id is not None and db.scalar(
        select(Category.id).where(Category.id == payload.category_id, Category.user_id == user_id)
    ) is None:
        raise AuthError("Category not found", status_code=404)
    if payload.account_id is not None and db.scalar(
        select(Account.id).where(Account.id == payload.account_id, Account.user_id == user_id)
    ) is None:
        raise AuthError("Account not found", status_code=404)

    mem = db.scalar(
        select(MerchantMemory).where(MerchantMemory.user_id == user_id, MerchantMemory.merchant_key == key)
    )
    if mem is None:
        mem = MerchantMemory(
            user_id=user_id,
            merchant_key=key,
            merchant_display=payload.merchant[:160],
            category_id=payload.category_id,
            account_id=payload.account_id,
            use_count=1,
        )
        db.add(mem)
    else:
        mem.merchant_display = payload.merchant[:160]
        if payload.category_id is not None:
            mem.category_id = payload.category_id
        if payload.account_id is not None:
            mem.account_id = payload.account_id
        mem.use_count = (mem.use_count or 0) + 1
    db.commit()
    db.refresh(mem)
    return _to_public(db, mem)


def list_memories(db: Session, user_id: UUID) -> list[MerchantMemoryPublic]:
    rows = db.scalars(
        select(MerchantMemory)
        .where(MerchantMemory.user_id == user_id)
        .order_by(MerchantMemory.use_count.desc(), MerchantMemory.merchant_display)
    ).all()
    return [_to_public(db, mem) for mem in rows]


def delete_memory(db: Session, user_id: UUID, memory_id: UUID) -> None:
    mem = db.scalar(
        select(MerchantMemory).where(MerchantMemory.id == memory_id, MerchantMemory.user_id == user_id)
    )
    if mem is None:
        raise AuthError("Memory not found", status_code=404)
    db.delete(mem)
    db.commit()
