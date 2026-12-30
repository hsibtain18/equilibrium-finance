from __future__ import annotations

import uuid
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import JSON, Boolean, Date, DateTime, ForeignKey, Integer, Numeric, String, UniqueConstraint, func
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class StatementImport(Base):
    """One saved statement. The file itself is never kept."""

    __tablename__ = "statement_imports"
    __table_args__ = (UniqueConstraint("user_id", "client_key", name="uq_statement_imports_user_client_key"),)

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    account_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("accounts.id", ondelete="CASCADE"), nullable=False
    )
    client_key: Mapped[str] = mapped_column(String(64), nullable=False)
    file_name: Mapped[str] = mapped_column(String(160), nullable=False)
    date_from: Mapped[date] = mapped_column(Date, nullable=False)
    date_to: Mapped[date] = mapped_column(Date, nullable=False)
    saved: Mapped[int] = mapped_column(Integer, nullable=False)
    money_in: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    money_out: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    # What was added to the balance on top of the entries themselves, so undo can take it back.
    balance_adjustment: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    # Whether transfers also changed the other account's balance, so undo reverses the same ones.
    moved_other_accounts: Mapped[bool] = mapped_column(Boolean, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)


class StatementLayout(Base):
    """Which column is which, for a statement the person had to explain once."""

    __tablename__ = "statement_layouts"
    __table_args__ = (UniqueConstraint("user_id", "layout", name="uq_statement_layouts_user_layout"),)

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    layout: Mapped[str] = mapped_column(String(40), nullable=False)
    columns: Mapped[dict[str, int]] = mapped_column(JSON, nullable=False)
