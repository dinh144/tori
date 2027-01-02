import os
import secrets
from base64 import b32encode
from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta
from typing import Annotated, Literal
from urllib.parse import quote, urlencode
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field, SecretStr
from sqlalchemy import ColumnElement, and_, delete, func, select
from sqlalchemy.orm import Session

from tori.account import NewPassword, set_password
from tori.account_mail import queue_proof
from tori.auth import (
    check_two_step_code,
    count_attempt,
    current_user,
    issue_session,
    lock_two_step_address,
    password_request,
    passwords,
    rate_limit,
    require_origin,
    session_cookie,
    token_hash,
    two_step_limit,
)
from tori.checkout import conflict, lock_login_user
from tori.db import Database
from tori.models import Session as LoginSession
from tori.models import TwoStepFactor, User
from tori.two_step import (
    TwoStepCode,
    accept_code,
    accept_totp,
    end_challenges,
    recovery_digest,
    seal_secret,
    staff_roles,
    two_step_cipher,
)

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


class TwoStepSetup(BaseModel):
    key: str
    uri: str


class TwoStepDisable(TwoStepCode):
    password: SecretStr = Field(min_length=1, max_length=256)


def two_step_enrollment_open() -> bool:
    return os.environ.get("TORI_TWO_STEP_ENROLLMENT") == "on"


@router.get("/two-step")
def two_step_state(request: Request, db: Database) -> dict[str, bool]:
    user = lock_account(request, db)
    factor = db.get(TwoStepFactor, user.id) if user.role in staff_roles else None
    return {
        "available": (
            user.role in staff_roles
            and two_step_enrollment_open()
            and two_step_cipher() is not None
        ),
        "enabled": factor is not None and factor.last_accepted_step is not None,
    }


@router.post("/two-step/setup", dependencies=mutation)
def setup_two_step(request: Request, db: Database) -> TwoStepSetup:
    user = lock_account(request, db)
    cipher = two_step_cipher()
    if user.role not in staff_roles or not two_step_enrollment_open() or cipher is None:
        raise HTTPException(403, detail={"code": "two_step_unavailable"})
    require_recent_sign_in(request, db)
    two_step_limit(db, request, user.id, "setup")
    factor = db.get(TwoStepFactor, user.id)
    if factor is not None and factor.last_accepted_step is not None:
        raise conflict("two_step_enabled")
    secret = secrets.token_bytes(20)
    encrypted = seal_secret(cipher, user.id, secret)
    if factor is None:
        db.add(TwoStepFactor(user_id=user.id, encrypted_secret=encrypted))
    else:
        factor.encrypted_secret = encrypted
    key = b32encode(secret).decode("ascii")
    label = quote(user.email, safe="")
    query = urlencode({"secret": key, "issuer": "Tori"})
    db.commit()
    return TwoStepSetup(key=key, uri=f"otpauth://totp/Tori:{label}?{query}")


@router.post("/two-step/confirm", dependencies=mutation)
def confirm_two_step(
    data: TwoStepCode, request: Request, response: Response, db: Database
) -> dict[str, list[str]]:
    address_key = lock_two_step_address(db, request)
    user = lock_account(request, db)
    cipher = two_step_cipher()
    if user.role not in staff_roles or not two_step_enrollment_open() or cipher is None:
        raise HTTPException(403, detail={"code": "two_step_unavailable"})
    require_recent_sign_in(request, db)
    factor = db.get(TwoStepFactor, user.id)
    if factor is None or factor.last_accepted_step is not None:
        raise HTTPException(400, detail={"code": "two_step_invalid"})
    if not check_two_step_code(
        db,
        address_key,
        user.id,
        lambda: accept_totp(
            cipher, factor, data.code.get_secret_value().strip(), pending=True
        ),
    ):
        raise HTTPException(400, detail={"code": "two_step_invalid"})
    codes = [secrets.token_hex(16) for _ in range(10)]
    factor.recovery_hashes = [recovery_digest(code) for code in codes]
    db.execute(delete(LoginSession).where(other_sessions(request, user)))
    issue_session(db, request, response, user, proved=True)
    return {"recovery_codes": codes}


async def disable_request(
    data: TwoStepDisable, request: Request, response: Response
) -> AsyncIterator[TwoStepDisable]:
    def count(db: Session) -> None:
        user = current_user(request, response, db)
        if user.role not in staff_roles:
            raise HTTPException(403, detail={"code": "two_step_unavailable"})
        # Password attempts have their own cap. Only requests that reach the
        # authenticator use the shared code-attempt budget.
        two_step_limit(db, request, user.id, "disable-password")
        db.commit()

    async with password_request(count):
        yield data


@router.post("/two-step/disable", status_code=204, dependencies=mutation)
def disable_two_step(
    data: Annotated[TwoStepDisable, Depends(disable_request, scope="function")],
    request: Request,
    db: Database,
) -> Response:
    address_key = lock_two_step_address(db, request)
    user = lock_account(request, db)
    if user.role not in staff_roles:
        raise HTTPException(403, detail={"code": "two_step_unavailable"})
    factor = db.get(TwoStepFactor, user.id)
    if (
        factor is None
        or factor.last_accepted_step is None
        or user.password_hash is None
        or not passwords.verify(data.password.get_secret_value(), user.password_hash)
    ):
        raise HTTPException(400, detail={"code": "two_step_disable_refused"})
    if not check_two_step_code(
        db,
        address_key,
        user.id,
        lambda: accept_code(two_step_cipher(), factor, data.code.get_secret_value()),
    ):
        raise HTTPException(400, detail={"code": "two_step_disable_refused"})
    end_challenges(db, user.id)
    db.delete(factor)
    db.execute(delete(LoginSession).where(other_sessions(request, user)))
    response = Response(status_code=204)
    issue_session(db, request, response, user, proved=True)
    return response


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
