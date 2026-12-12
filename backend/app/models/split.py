from __future__ import annotations

import uuid
from decimal import Decimal

from sqlalchemy import Boolean, ForeignKey, Integer, Numeric, String, false
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class TransactionSplit(Base):
    __tablename__ = "transaction_splits"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    transaction_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("transactions.id", ondelete="CASCADE"), nullable=False, index=True
    )
    person_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("people.id", ondelete="SET NULL"), nullable=True
    )
    user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    share_type: Mapped[str] = mapped_column(String(20), nullable=False, server_default="equal")
    shares: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    amount: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    # A co-payer paid their own share at the till, so they owe nothing for this line.
    is_payer: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default=false())
    # Cash the co-payer actually handed over. NULL on a co-payer means they paid exactly their share.
    paid_amount: Mapped[Decimal | None] = mapped_column(Numeric(14, 2), nullable=True)


def covered_amount(split: TransactionSplit) -> Decimal:
    """What this person paid in cash toward the line: 0 unless they are a co-payer."""
    if not split.is_payer:
        return Decimal("0")
    if split.paid_amount is not None:
        return Decimal(split.paid_amount)
    return Decimal(split.amount)
