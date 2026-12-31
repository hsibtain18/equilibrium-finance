"""Drafts saved while offline."""

from __future__ import annotations

import json
from datetime import date
from decimal import Decimal
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.audit import OfflineDraft
from app.schemas.v1_extra import ExpenseCreateV2, OfflineDraftCreate, OfflineDraftPublic, SplitLine
from app.services.auth import AuthError
from app.services.expenses import create_expense_v2


def queue_offline_draft(db: Session, user_id: UUID, payload: OfflineDraftCreate) -> OfflineDraft:
    try:
        json.loads(payload.payload_json)
    except json.JSONDecodeError as exc:
        raise AuthError("payload_json must be valid JSON", status_code=400) from exc
    draft = OfflineDraft(user_id=user_id, payload_json=payload.payload_json, status="queued")
    db.add(draft)
    db.commit()
    db.refresh(draft)
    return draft


def list_offline_drafts(db: Session, user_id: UUID) -> list[OfflineDraftPublic]:
    rows = db.scalars(
        select(OfflineDraft)
        .where(OfflineDraft.user_id == user_id)
        .order_by(OfflineDraft.created_at.desc())
    ).all()
    return [OfflineDraftPublic.model_validate(d) for d in rows]


def has_queued_drafts(db: Session, user_id: UUID) -> bool:
    queued = select(OfflineDraft.id).where(OfflineDraft.user_id == user_id, OfflineDraft.status == "queued")
    return db.scalar(queued.limit(1)) is not None


def push_offline_drafts(db: Session, user_id: UUID) -> dict:
    drafts = db.scalars(
        select(OfflineDraft).where(OfflineDraft.user_id == user_id, OfflineDraft.status == "queued")
    ).all()
    pushed = 0
    for draft in drafts:
        data = json.loads(draft.payload_json)
        kind = data.get("kind")
        if kind == "expense":
            create_expense_v2(
                db,
                user_id,
                ExpenseCreateV2(
                    account_id=UUID(data["account_id"]),
                    category_id=UUID(data["category_id"]) if data.get("category_id") else None,
                    amount=Decimal(str(data["amount"])),
                    occurred_on=date.fromisoformat(data["occurred_on"]),
                    note=data.get("note"),
                    merchant=data.get("merchant"),
                    tags=data.get("tags"),
                    splits=[SplitLine(**s) for s in data.get("splits", [])],
                ),
            )
            draft.status = "pushed"
            pushed += 1
        else:
            draft.status = "skipped"
    db.commit()
    return {"pushed": pushed, "total": len(drafts)}
