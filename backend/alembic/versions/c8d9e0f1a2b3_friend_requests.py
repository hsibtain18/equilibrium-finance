"""friend requests

Revision ID: c8d9e0f1a2b3
Revises: b7c8d9e0f1a2
Create Date: 2026-12-10
"""

from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "c8d9e0f1a2b3"
down_revision: Union[str, None] = "b7c8d9e0f1a2"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "friend_requests",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("requester_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("addressee_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=True),
        sa.Column("addressee_email", sa.String(320), nullable=False),
        sa.Column("requester_person_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("people.id", ondelete="SET NULL"), nullable=True),
        sa.Column("invite_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("invites.id", ondelete="SET NULL"), nullable=True),
        sa.Column("status", sa.String(20), nullable=False, server_default="pending"),
        sa.Column("email_status", sa.String(20), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("responded_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index("ix_friend_requests_requester_id", "friend_requests", ["requester_id"])
    op.create_index("ix_friend_requests_addressee_id", "friend_requests", ["addressee_id"])
    op.create_index("ix_friend_requests_addressee_email", "friend_requests", ["addressee_email"])
    op.create_index(
        "uq_friend_requests_pending",
        "friend_requests",
        ["requester_id", "addressee_email"],
        unique=True,
        postgresql_where=sa.text("status = 'pending'"),
    )


def downgrade() -> None:
    op.drop_index("uq_friend_requests_pending", table_name="friend_requests")
    op.drop_index("ix_friend_requests_addressee_email", table_name="friend_requests")
    op.drop_index("ix_friend_requests_addressee_id", table_name="friend_requests")
    op.drop_index("ix_friend_requests_requester_id", table_name="friend_requests")
    op.drop_table("friend_requests")
