from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, require_ledger_writable
from app.db.session import get_db
from app.models.user import User
from app.schemas.friends import (
    FriendRequestCreate,
    FriendRequestPublic,
    FriendRequestResult,
    FriendRequestsResponse,
    FriendSearchResult,
)
from app.services import friends as friends_service
from app.services.auth import AuthError

router = APIRouter(prefix="/friends", tags=["friends"])


def _http(exc: AuthError) -> HTTPException:
    return HTTPException(status_code=exc.status_code, detail=exc.message)


@router.get("/search", response_model=FriendSearchResult)
def search_friend(
    email: str = Query(min_length=3, max_length=320),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> FriendSearchResult:
    try:
        return friends_service.search_by_email(db, current_user, email)
    except AuthError as exc:
        raise _http(exc) from exc


@router.get("/requests", response_model=FriendRequestsResponse)
def get_requests(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> FriendRequestsResponse:
    return friends_service.list_requests(db, current_user)


@router.post("/requests", response_model=FriendRequestResult, status_code=status.HTTP_201_CREATED)
def post_request(
    payload: FriendRequestCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_ledger_writable),
) -> FriendRequestResult:
    try:
        return friends_service.send_request(db, current_user, str(payload.email), payload.name)
    except AuthError as exc:
        raise _http(exc) from exc


@router.post("/requests/{request_id}/accept", response_model=FriendRequestResult)
def accept(
    request_id: UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_ledger_writable),
) -> FriendRequestResult:
    try:
        return friends_service.accept_request(db, current_user, request_id)
    except AuthError as exc:
        raise _http(exc) from exc


@router.post("/requests/{request_id}/decline", response_model=FriendRequestPublic)
def decline(
    request_id: UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> FriendRequestPublic:
    try:
        return friends_service.decline_request(db, current_user, request_id)
    except AuthError as exc:
        raise _http(exc) from exc


@router.delete("/requests/{request_id}", status_code=status.HTTP_204_NO_CONTENT)
def cancel(
    request_id: UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> Response:
    try:
        friends_service.cancel_request(db, current_user, request_id)
    except AuthError as exc:
        raise _http(exc) from exc
    return Response(status_code=status.HTTP_204_NO_CONTENT)
