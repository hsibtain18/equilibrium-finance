from __future__ import annotations

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, EmailStr, Field


class FriendSearchResult(BaseModel):
    email: str
    found: bool
    name: str | None = None
    # none | self | friend | request_sent | request_received | other_country
    # (other_country: the account is in a different country/currency, so they can't connect)
    relationship: str = "none"
    request_id: UUID | None = None


class FriendRequestCreate(BaseModel):
    email: EmailStr
    name: str | None = Field(default=None, max_length=120)


class FriendRequestPublic(BaseModel):
    id: UUID
    direction: str  # incoming | outgoing
    status: str  # pending | accepted | declined | cancelled
    other_name: str
    other_email: str
    other_on_app: bool
    other_avatar_url: str | None = None
    email_status: str | None = None  # sent | failed | not_configured
    created_at: datetime


class FriendRequestResult(BaseModel):
    request: FriendRequestPublic
    outcome: str  # request_sent | invite_sent | accepted
    message: str
    # Only for people without an account yet; lets the user share it manually if email is not set up.
    invite_link: str | None = None
    # The new friend in the caller's own contacts, so the app can open their history right away.
    person_id: UUID | None = None


class FriendRequestsResponse(BaseModel):
    incoming: list[FriendRequestPublic]
    outgoing: list[FriendRequestPublic]
