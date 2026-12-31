"""Friend search, requests, invites and the notifications/emails that go with them."""

from __future__ import annotations

import logging
import secrets
from datetime import datetime, timedelta, timezone
from urllib.parse import quote
from uuid import UUID

from sqlalchemy import ColumnElement, func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.countries import country_of, currency_for
from app.models.audit import AppNotification
from app.models.friend import FriendRequest
from app.models.person import Person
from app.models.settings import Invite, UserSettings
from app.models.user import User
from app.schemas.friends import (
    FriendRequestPublic,
    FriendRequestResult,
    FriendRequestsResponse,
    FriendSearchResult,
)
from app.services import mailer, push
from app.services.auth import AuthError, normalize_email
from app.services.email_verification import require_verified
from app.services.throttle import assert_allowed

logger = logging.getLogger("equilibrium.friends")

DECLINE_COOLDOWN = timedelta(days=7)


# --- helpers ---------------------------------------------------------------


def _same_country(a: User, b: User) -> bool:
    return (a.country_code or "PK") == (b.country_code or "PK")


def _cross_country_message(me: User, other: User) -> str:
    """Why two profiles can't connect. One profile has one currency, so friends share it."""
    return (
        f"{display_name_for_plain(other)} is on a {country_of(other.country_code).name} profile "
        f"({currency_for(other.country_code)}) and yours is {country_of(me.country_code).name} "
        f"({currency_for(me.country_code)}). Friends must share the same country and currency, "
        "so you can't connect."
    )


def display_name_for_plain(user: User) -> str:
    return (user.full_name or user.email.split("@")[0]).strip()


def display_name_for(db: Session, user: User) -> str:
    custom = db.scalar(select(UserSettings.display_name).where(UserSettings.user_id == user.id))
    return (custom or user.full_name or user.email.split("@")[0]).strip()


def _find_user(db: Session, email: str) -> User | None:
    """An account that hasn't confirmed this address may not be its owner's, so it doesn't count."""
    return db.scalar(
        select(User).where(User.email == email, User.is_active.is_(True), User.email_verified.is_(True))
    )


def _addressed_to(user_id: UUID) -> ColumnElement[bool]:
    """Requests for this person, including ones sent to their address, once they confirmed it."""
    my_email = select(User.email).where(User.id == user_id, User.email_verified.is_(True)).scalar_subquery()
    return or_(FriendRequest.addressee_id == user_id, FriendRequest.addressee_email == my_email)


def _friend_person(db: Session, owner_id: UUID, other: User) -> Person | None:
    return db.scalar(
        select(Person).where(
            Person.owner_user_id == owner_id,
            Person.linked_user_id == other.id,
            Person.status == "on_app",
        )
    )


def _is_friend(db: Session, owner_id: UUID, other: User) -> bool:
    """A friend you deleted can be added again."""
    person = _friend_person(db, owner_id, other)
    return person is not None and not person.is_archived


def _pending(db: Session, requester_id: UUID, email: str) -> FriendRequest | None:
    return db.scalar(
        select(FriendRequest).where(
            FriendRequest.requester_id == requester_id,
            FriendRequest.addressee_email == email,
            FriendRequest.status == "pending",
        )
    )


def _notify(db: Session, user_id: UUID, title: str, body: str, kind: str) -> None:
    db.add(AppNotification(user_id=user_id, title=title, body=body, kind=kind))


def _public(db: Session, req: FriendRequest, viewer_id: UUID) -> FriendRequestPublic:
    if req.requester_id != viewer_id:
        requester = db.get(User, req.requester_id)
        name = display_name_for(db, requester) if requester else "Someone"
        other_email = requester.email if requester else ""
        direction, on_app = "incoming", True
        photo = requester.avatar_url if requester else None
    else:
        person = db.get(Person, req.requester_person_id) if req.requester_person_id else None
        name = person.display_name if person else req.addressee_email.split("@")[0]
        other_email, direction, on_app = req.addressee_email, "outgoing", req.addressee_id is not None
        photo = None  # they haven't accepted yet
    return FriendRequestPublic(
        id=req.id,
        direction=direction,
        status=req.status,
        other_name=name,
        other_email=other_email,
        other_on_app=on_app,
        other_avatar_url=photo,
        email_status=req.email_status,
        created_at=req.created_at,
    )


# --- search ----------------------------------------------------------------


def search_by_email(db: Session, me: User, raw_email: str) -> FriendSearchResult:
    """Exact-email lookup only. Partial matching would let anyone enumerate registered users."""
    assert_allowed(
        "friend-search", str(me.id), limit=20, window_seconds=60, message="Too many searches. Try again shortly."
    )
    email = normalize_email(raw_email)
    if "@" not in email or len(email) > 320 or " " in email:
        raise AuthError("Enter a full email address", status_code=422)
    if email == me.email:
        return FriendSearchResult(email=email, found=True, name=display_name_for(db, me), relationship="self")
    target = _find_user(db, email)
    if target is None:
        pending = _pending(db, me.id, email)
        return FriendSearchResult(
            email=email,
            found=False,
            relationship="request_sent" if pending else "none",
            request_id=pending.id if pending else None,
        )
    result = FriendSearchResult(email=email, found=True, name=display_name_for(db, target))
    if not _same_country(me, target):
        result.relationship = "other_country"
        return result
    if _is_friend(db, me.id, target):
        result.relationship = "friend"
        return result
    outgoing = _pending(db, me.id, email)
    if outgoing:
        result.relationship, result.request_id = "request_sent", outgoing.id
        return result
    incoming = _pending(db, target.id, me.email)
    if incoming:
        result.relationship, result.request_id = "request_received", incoming.id
    return result


# --- send ------------------------------------------------------------------


def _person_for_email(db: Session, owner_id: UUID, email: str, name: str) -> Person:
    person = db.scalar(
        select(Person).where(Person.owner_user_id == owner_id, func.lower(Person.email) == email)
    )
    if person is None:
        person = Person(owner_user_id=owner_id, display_name=name, email=email, status="invited")
        db.add(person)
        db.flush()
    elif person.status == "name_only":
        person.status = "invited"
    person.is_archived = False
    return person


def send_request(db: Session, me: User, raw_email: str, name: str | None) -> FriendRequestResult:
    require_verified(me)
    assert_allowed(
        "friend-request", str(me.id), limit=15, window_seconds=3600, message="Too many requests. Try again later."
    )
    email = normalize_email(raw_email)
    if email == me.email:
        raise AuthError("You can't add yourself", status_code=400)

    target = _find_user(db, email)
    if target and not _same_country(me, target):
        raise AuthError(_cross_country_message(me, target), status_code=409)
    if target and _is_friend(db, me.id, target):
        raise AuthError("You are already friends", status_code=409)
    if _pending(db, me.id, email):
        raise AuthError("A request to this email is already pending", status_code=409)

    if target:
        reverse = _pending(db, target.id, me.email)
        if reverse is not None:
            return _accept(db, reverse, me)

    recent_decline = db.scalar(
        select(FriendRequest.id).where(
            FriendRequest.requester_id == me.id,
            FriendRequest.addressee_email == email,
            FriendRequest.status == "declined",
            FriendRequest.responded_at > datetime.now(timezone.utc) - DECLINE_COOLDOWN,
        )
    )
    if recent_decline:
        raise AuthError("This request can't be sent right now. Try again later.", status_code=409)

    my_name = display_name_for(db, me)
    contact_name = (name or "").strip() or (display_name_for(db, target) if target else email.split("@")[0])
    person = _person_for_email(db, me.id, email, contact_name)

    invite: Invite | None = None
    if target is None:
        invite = Invite(
            owner_user_id=me.id,
            person_id=person.id,
            channel="email",
            target=email,
            token=secrets.token_urlsafe(24),
            status="queued",
        )
        db.add(invite)
        db.flush()

    req = FriendRequest(
        requester_id=me.id,
        addressee_id=target.id if target else None,
        addressee_email=email,
        requester_person_id=person.id,
        invite_id=invite.id if invite else None,
        status="pending",
    )
    db.add(req)

    if target:
        _notify(
            db,
            target.id,
            "New friend request",
            f"{my_name} ({me.email}) wants to connect with you on USplit. "
            "Accept to split expenses and track IOUs together.",
            "friend_request",
        )
        _notify(db, me.id, "Friend request sent", f"We told {contact_name} you want to connect.", "friend")
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise AuthError("A request to this email is already pending", status_code=409) from exc
    db.refresh(req)

    if target:
        push.notify_phone(db, target.id, push.friend_request(my_name), "/friends/add?tab=requests")
        text, html_body = mailer.render_email(
            f"{my_name} wants to connect with you",
            [
                f"{my_name} ({me.email}) sent you a friend request on USplit.",
                "Accept it to split expenses, share trips and keep IOUs in sync.",
            ],
            cta_label="Review request",
            cta_url=mailer.open_in_app("friends/add?tab=requests"),
            plain=True,
        )
        status = mailer.send_email(
            mailer.Outgoing(email, f"{my_name} wants to connect with you on USplit", text, html_body)
        )
        outcome, invite_link = "request_sent", None
        message = {
            mailer.SENT: f"Friend request sent. We emailed {email}.",
            mailer.FAILED: f"Friend request sent. The email to {email} could not be delivered.",
            mailer.NOT_CONFIGURED: "Friend request sent. They'll see it in the app (email delivery isn't set up on this server).",
        }[status]
    else:
        assert invite is not None
        invite_link = mailer.open_in_app(
            f"auth/register?email={quote(email)}&invite={invite.token}&country={me.country_code}"
        )
        text, html_body = mailer.render_email(
            f"{my_name} invited you to USplit",
            [
                f"{my_name} ({me.email}) wants to split expenses and track IOUs with you on USplit.",
                "Create a free account with this email address to connect.",
            ],
            cta_label="Join USplit",
            cta_url=invite_link,
            plain=True,
        )
        status = mailer.send_email(
            mailer.Outgoing(email, f"{my_name} invited you to USplit", text, html_body)
        )
        outcome = "invite_sent"
        invite.status = status
        message = {
            mailer.SENT: f"Invitation emailed to {email}.",
            mailer.FAILED: f"Invitation saved, but the email to {email} could not be delivered. Share the link manually.",
            mailer.NOT_CONFIGURED: "Invitation saved, but this server has no email set up. Share the link manually.",
        }[status]
        _notify(
            db,
            me.id,
            "Invitation sent" if status == mailer.SENT else "Invitation not emailed",
            message,
            "invite",
        )
    req.email_status = status
    db.commit()
    db.refresh(req)
    return FriendRequestResult(
        request=_public(db, req, me.id), outcome=outcome, message=message, invite_link=invite_link
    )


# --- respond ---------------------------------------------------------------


def _accept(db: Session, req: FriendRequest, acceptor: User) -> FriendRequestResult:
    requester = db.get(User, req.requester_id)
    if requester is None:
        raise AuthError("Request not found", status_code=404)
    now = datetime.now(timezone.utc)
    if not _same_country(requester, acceptor):
        req.status, req.responded_at = "cancelled", now
        db.commit()
        raise AuthError(_cross_country_message(acceptor, requester), status_code=409)
    req.status, req.responded_at, req.addressee_id = "accepted", now, acceptor.id

    their_person = db.get(Person, req.requester_person_id) if req.requester_person_id else None
    if their_person is None:
        their_person = db.scalar(
            select(Person).where(Person.owner_user_id == requester.id, func.lower(Person.email) == acceptor.email)
        )
    if their_person is None:
        their_person = Person(
            owner_user_id=requester.id, display_name=display_name_for(db, acceptor), email=acceptor.email
        )
        db.add(their_person)
    their_person.linked_user_id, their_person.status = acceptor.id, "on_app"
    their_person.is_archived = False

    mine = db.scalar(
        select(Person).where(
            Person.owner_user_id == acceptor.id,
            (Person.linked_user_id == requester.id) | (func.lower(Person.email) == requester.email),
        )
    )
    requester_name = display_name_for(db, requester)
    acceptor_name = display_name_for(db, acceptor)
    if mine is None:
        mine = Person(owner_user_id=acceptor.id, display_name=requester_name, email=requester.email)
        db.add(mine)
    mine.linked_user_id, mine.status = requester.id, "on_app"
    mine.is_archived = False

    if req.invite_id:
        invite = db.get(Invite, req.invite_id)
        if invite:
            invite.status = "accepted"

    _notify(
        db,
        requester.id,
        "Friend request accepted",
        f"{acceptor_name} accepted your request. You can now split expenses and record IOUs together.",
        "friend",
    )
    _notify(db, acceptor.id, "You're connected", f"You and {requester_name} are now friends.", "friend")
    db.commit()
    db.refresh(req)

    text, html_body = mailer.render_email(
        f"{acceptor_name} accepted your friend request",
        [f"You and {acceptor_name} are now connected. You can split expenses and record IOUs together."],
        cta_label="See your history together",
        cta_url=mailer.app_url(f"/friends/{their_person.id}"),
        plain=True,
    )
    mailer.send_email_background(
        mailer.Outgoing(requester.email, f"{acceptor_name} accepted your friend request", text, html_body)
    )
    return FriendRequestResult(
        request=_public(db, req, acceptor.id),
        outcome="accepted",
        message=f"You and {requester_name} are now friends.",
        person_id=mine.id,
    )


def _load_for_addressee(db: Session, me: User, request_id: UUID) -> FriendRequest:
    req = db.scalar(
        select(FriendRequest).where(
            FriendRequest.id == request_id,
            FriendRequest.status == "pending",
            _addressed_to(me.id),
        )
    )
    if req is None:
        raise AuthError("Request not found", status_code=404)
    return req


def accept_request(db: Session, me: User, request_id: UUID) -> FriendRequestResult:
    return _accept(db, _load_for_addressee(db, me, request_id), me)


def decline_request(db: Session, me: User, request_id: UUID) -> FriendRequestPublic:
    req = _load_for_addressee(db, me, request_id)
    req.status, req.responded_at, req.addressee_id = "declined", datetime.now(timezone.utc), me.id
    db.commit()
    db.refresh(req)
    return _public(db, req, me.id)


def cancel_request(db: Session, me: User, request_id: UUID) -> None:
    req = db.scalar(
        select(FriendRequest).where(
            FriendRequest.id == request_id,
            FriendRequest.requester_id == me.id,
            FriendRequest.status == "pending",
        )
    )
    if req is None:
        raise AuthError("Request not found", status_code=404)
    req.status, req.responded_at = "cancelled", datetime.now(timezone.utc)
    db.commit()


def list_requests(db: Session, me: User) -> FriendRequestsResponse:
    # One query for both directions (each round trip to the database is expensive).
    rows = db.scalars(
        select(FriendRequest)
        .where(
            FriendRequest.status == "pending",
            (FriendRequest.requester_id == me.id)
            | _addressed_to(me.id),
        )
        .order_by(FriendRequest.created_at.desc())
    ).all()
    incoming = [r for r in rows if r.requester_id != me.id]
    outgoing = [r for r in rows if r.requester_id == me.id]
    return FriendRequestsResponse(
        incoming=[_public(db, r, me.id) for r in incoming],
        outgoing=[_public(db, r, me.id) for r in outgoing],
    )


def pending_incoming_count(db: Session, user_id: UUID) -> int:
    return (
        db.scalar(
            select(func.count())
            .select_from(FriendRequest)
            .where(
                FriendRequest.status == "pending",
                _addressed_to(user_id),
            )
        )
        or 0
    )


# --- signup hook -------------------------------------------------------------


def claim_requests_for_new_user(db: Session, user: User) -> None:
    """A new account inherits friend requests/invites that were sent to its email. Never raises."""
    try:
        rows = db.scalars(
            select(FriendRequest).where(
                FriendRequest.addressee_email == user.email,
                FriendRequest.addressee_id.is_(None),
                FriendRequest.status == "pending",
            )
        ).all()
        for req in rows:
            requester = db.get(User, req.requester_id)
            if requester is not None and not _same_country(requester, user):
                # Signed up in another country than the inviter: the two can't connect.
                req.status, req.responded_at, req.addressee_id = "cancelled", datetime.now(timezone.utc), user.id
                if req.invite_id:
                    invite = db.get(Invite, req.invite_id)
                    if invite:
                        invite.status = "cancelled"
                _notify(
                    db,
                    requester.id,
                    "Invitation can't connect",
                    f"{user.email} joined in {country_of(user.country_code).name}, but you use "
                    f"{currency_for(requester.country_code)}. Friends must share a country and currency.",
                    "friend",
                )
                continue
            req.addressee_id = user.id
            if req.invite_id:
                invite = db.get(Invite, req.invite_id)
                if invite:
                    invite.status = "joined"
            who = display_name_for(db, requester) if requester else "Someone"
            _notify(
                db,
                user.id,
                "Friend request waiting",
                f"{who} invited you to connect. Accept to start splitting expenses together.",
                "friend_request",
            )
        if rows:
            db.commit()
    except Exception:  # noqa: BLE001 - signup must not fail because of this
        db.rollback()
        logger.exception("Could not attach pending friend requests for %s", user.email)
