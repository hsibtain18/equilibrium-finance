from __future__ import annotations

import uuid
from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import Boolean, DateTime, String, func
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.countries import country_of, currency_for
from app.db.base import Base

if TYPE_CHECKING:
    from app.models.refresh_token import RefreshToken


class User(Base):
    __tablename__ = "users"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )
    email: Mapped[str] = mapped_column(String(320), unique=True, index=True, nullable=False)
    password_hash: Mapped[str | None] = mapped_column(String(255), nullable=True)
    full_name: Mapped[str | None] = mapped_column(String(120), nullable=True)
    avatar_url: Mapped[str | None] = mapped_column(String(2048), nullable=True)
    # False only for a password sign-up that hasn't typed its emailed code yet.
    email_verified: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, server_default="true")
    welcome_sent: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="false")
    # "free" or "plus". Plus is granted by the admin until it can be bought.
    plan: Mapped[str] = mapped_column(String(16), nullable=False, default="free", server_default="free")
    # Home country. It fixes the profile's one currency (see app/core/countries.py).
    country_code: Mapped[str] = mapped_column(String(2), nullable=False, server_default="PK")
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="true")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )

    @property
    def has_password(self) -> bool:
        return self.password_hash is not None

    @property
    def currency_code(self) -> str:
        return currency_for(self.country_code)

    @property
    def country_name(self) -> str:
        return country_of(self.country_code).name

    refresh_tokens: Mapped[list[RefreshToken]] = relationship(
        back_populates="user",
        cascade="all, delete-orphan",
    )
