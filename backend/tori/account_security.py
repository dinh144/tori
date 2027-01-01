from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field, SecretStr
from sqlalchemy import ColumnElement, and_, delete, func, select
from sqlalchemy.orm import Session

from tori.account import NewPassword, set_password
from tori.account_mail import queue_proof
from tori.auth import (
    count_attempt,
    current_user,
    issue_session,
    password_request,
    passwords,
    rate_limit,
    require_origin,
    session_cookie,
    token_hash,
)
from tori.checkout import conflict, lock_login_user
from tori.db import Database
from tori.models import PushSubscription, User
from tori.models import Session as LoginSession

router = APIRouter(prefix="/me")
mutation = [Depends(require_origin)]
# In half an hour for one account, wherever the requests come from.
max_requests = 3
password_tries = 10
SignedIn = Annotated[User, Depends(current_user)]
# What cannot be undone, or reads what others typed, needs more than an open session.
recent_sign_in = timedelta(minutes=15)


class PasswordState(BaseModel):
    set: bool


class SignedInDevice(BaseModel):
    id: UUID
    browser: str | None
    system: str | None
    created_at: datetime
    last_used_at: datetime
    current: bool


class PasswordChange(NewPassword):
    current_password: Annotated[SecretStr, Field(min_length=1, max_length=256)]


def lock_account(request: Request, db: Database) -> User:
    user = lock_login_user(request, db)
    if user is None:
        raise HTTPException(401, detail={"code": "session_required"})
    return user


def limit_account(
    db: Database,
    user: User,
    action: Literal["export", "deletion", "password", "password-link"],
    limit: int = max_requests,
) -> None:
    """The caller commits the count."""
    now = datetime.now(UTC)
    window = now.replace(minute=now.minute // 30 * 30, second=0, microsecond=0)
    if count_attempt(db, f"{action}:{user.id}", window) > limit:
        db.commit()
        wait = 1800 - int((now - window).total_seconds())
        raise HTTPException(429, "Too many requests", {"Retry-After": str(wait)})


def current_hash(request: Request) -> bytes:
    return token_hash(request.cookies[session_cookie])


def require_recent_sign_in(request: Request, db: Database) -> None:
    recent = select(LoginSession.id).where(
        LoginSession.token_hash == current_hash(request),
        LoginSession.proved_at > func.clock_timestamp() - recent_sign_in,
    )
    if db.scalar(recent) is None:
        raise HTTPException(401, detail={"code": "recent_sign_in_required"})


def other_sessions(request: Request, user: User) -> ColumnElement[bool]:
    return and_(
        LoginSession.user_id == user.id,
        LoginSession.token_hash != current_hash(request),
    )


@router.get("/password")
def password_state(user: SignedIn) -> PasswordState:
    return PasswordState(set=user.password_hash is not None)


async def change_request(
    data: PasswordChange, request: Request, response: Response
) -> AsyncIterator[PasswordChange]:
    def count(db: Session) -> None:
        user = current_user(request, response, db)
        # The same count as signing in: a borrowed session is no way around it.
        limit_account(db, user, "password", password_tries)
        rate_limit(db, request, account=user.email)

    async with password_request(count):
        yield data


@router.post("/password", status_code=204, dependencies=mutation)
def change_password(
    data: Annotated[PasswordChange, Depends(change_request, scope="function")],
    request: Request,
    user: SignedIn,
    db: Database,
) -> Response:
    # Another change may have ended since: read the password again under the lock.
    db.expire(user)
    user = lock_account(request, db)
    if user.password_hash is None:
        raise conflict("password_not_set")
    current = data.current_password.get_secret_value()
    if not passwords.verify(current, user.password_hash):
        raise HTTPException(400, detail={"code": "wrong_password"})
    set_password(db, user, data)
    queue_proof(db, "password_changed", user.email.lower(), user_id=user.id)
    db.execute(delete(PushSubscription).where(PushSubscription.user_id == user.id))
    db.execute(delete(LoginSession).where(other_sessions(request, user)))
    response = Response(status_code=204)
    # This replaces this session as well: someone may hold a copy of its cookie.
    issue_session(db, request, response, user, proved=True)
    return response


@router.post("/password/link", status_code=204, dependencies=mutation)
def mail_password_link(request: Request, user: SignedIn, db: Database) -> Response:
    """A first password needs the mailbox: an open session alone proves too little."""
    limit_account(db, user, "password-link")
    rate_limit(db, request, account=user.email)
    with db.begin():
        user = lock_account(request, db)
        if user.password_hash is not None:
            raise conflict("password_already_set")
        queue_proof(db, "reset", user.email.lower(), user_id=user.id)
    return Response(status_code=204)


@router.get("/sessions")
def list_sessions(request: Request, db: Database) -> list[SignedInDevice]:
    with db.begin():
        user = lock_account(request, db)
        here = LoginSession.token_hash == current_hash(request)
        rows = db.execute(
            select(
                LoginSession.id,
                LoginSession.browser,
                LoginSession.system,
                LoginSession.created_at,
                LoginSession.last_used_at,
                here.label("current"),
            )
            .where(
                LoginSession.user_id == user.id,
                LoginSession.role == user.role,
                LoginSession.expires_at > func.clock_timestamp(),
            )
            .order_by(here.desc(), LoginSession.last_used_at.desc(), LoginSession.id)
        )
        return [SignedInDevice.model_validate(dict(row._mapping)) for row in rows]


@router.delete("/sessions", status_code=204, dependencies=mutation)
def end_other_sessions(request: Request, db: Database) -> Response:
    with db.begin():
        user = lock_account(request, db)
        db.execute(delete(PushSubscription).where(PushSubscription.user_id == user.id))
        db.execute(delete(LoginSession).where(other_sessions(request, user)))
    return Response(status_code=204)


@router.delete("/sessions/{session_id}", status_code=204, dependencies=mutation)
def end_session(session_id: UUID, request: Request, db: Database) -> Response:
    with db.begin():
        user = lock_account(request, db)
        ended = db.scalar(
            delete(LoginSession)
            .where(other_sessions(request, user), LoginSession.id == session_id)
            .returning(LoginSession.id)
        )
        if ended is None:
            raise HTTPException(404, detail={"code": "session_not_found"})
    return Response(status_code=204)
