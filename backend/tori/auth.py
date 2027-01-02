import hashlib
import os
import re
import secrets
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from ipaddress import IPv6Address, ip_address, ip_network
from threading import Semaphore
from typing import Annotated, Literal, get_args
from uuid import UUID, uuid4

from anyio import CapacityLimiter
from anyio.lowlevel import RunVar
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.responses import JSONResponse, RedirectResponse
from pwdlib import PasswordHash
from pwdlib.hashers.argon2 import Argon2Hasher
from pydantic import BaseModel, Field, ValidationError
from sqlalchemy import case, delete, func, or_, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from tori.address import normalize_email
from tori.db import Database, db_session, limiter_of
from tori.login_providers import (
    FacebookLogin,
    GoogleLogin,
    LoginProvider,
    ProviderError,
    ProviderErrorCode,
    ProviderName,
)
from tori.models import (
    AssistantExchange,
    CartProposal,
    GuestSession,
    Identity,
    KnowledgeGap,
    LoginLimit,
    MailProof,
    OrderAccessGrant,
    SocialSignupProof,
    TwoStepChallenge,
    User,
)
from tori.models import Session as LoginSession
from tori.two_step import TwoStepCode, accept_code, enabled_factor, two_step_cipher

router = APIRouter()
password_turns = Semaphore(2)
# Requests with a password: so many have a database turn, so many more wait without one.
max_password_requests, max_password_queue = 4, 20
password_requests: RunVar[CapacityLimiter] = RunVar("password_requests")


@asynccontextmanager
async def password_request(count: Callable[[Session], None]) -> AsyncIterator[None]:
    """`count` applies the limits first, in a database turn that ends before the wait."""
    async with asynccontextmanager(db_session)() as db:
        await run_in_threadpool(count, db)
    limiter = limiter_of(password_requests, max_password_requests)
    if limiter.statistics().tasks_waiting >= max_password_queue:
        raise HTTPException(429, "Too many sign-in attempts", {"Retry-After": "10"})
    async with limiter:
        yield


class TwoAtOnce(Argon2Hasher):
    """The rest wait. Whoever has a turn only computes, so no turn waits for a lock."""

    def hash(self, password: str | bytes, *, salt: bytes | None = None) -> str:
        with password_turns:
            return super().hash(password, salt=salt)

    def verify(self, password: str | bytes, hash: str | bytes) -> bool:
        with password_turns:
            return super().verify(password, hash)


passwords = PasswordHash((TwoAtOnce(),))
dummy_hash = passwords.hash(secrets.token_urlsafe())
session_cookie = "__Host-tori"
two_step_cookie = "__Host-tori-two-step"
two_step_browser_cookie = "__Host-tori-two-step-browser"
two_step_lifetime = timedelta(minutes=5)
social_signup_cookie = "__Host-tori-social-signup"
session_lifetime = timedelta(days=7)
# Often enough to recognise a session by, rare enough to cost nothing.
last_use_step = timedelta(minutes=10)
# The first match wins: most browsers also claim to be Chrome or Safari.
browsers = (
    (r"\bEdg(e|A|iOS)?/", "Edge"),
    (r"\bOPR/|\bOpera", "Opera"),
    (r"\bSamsungBrowser/", "Samsung Internet"),
    (r"coc_coc_browser/", "Cốc Cốc"),
    (r"\bFBA[NV]/", "Facebook"),
    (r"\b(Firefox|FxiOS)/", "Firefox"),
    (r"\b(HeadlessChrome|Chromium)/", "Chromium"),
    (r"\b(Chrome|CriOS)/", "Chrome"),
    (r"\bSafari/", "Safari"),
)
systems = (
    (r"\biPhone\b", "iPhone"),
    (r"\biPad\b", "iPad"),
    (r"\bAndroid\b", "Android"),
    (r"\bWindows\b", "Windows"),
    (r"\bCrOS\b", "ChromeOS"),
    (r"\bMacintosh\b", "macOS"),
    (r"\bLinux\b", "Linux"),
)
# Per minute. A class shares one address, so an address may try many accounts.
account_attempts = 12
address_attempts = 120
# Per half hour and account, over every address: caps guessing from many IPs.
account_failures = 30
LoginErrorCode = (
    ProviderErrorCode
    | Literal[
        "invalid_state",
        "declined",
        "rate_limited",
        "email_missing",
        "account_unavailable",
    ]
)


def login_provider(provider: ProviderName) -> LoginProvider | None:
    origin = os.environ.get("APP_ORIGIN", "http://localhost:5173").rstrip("/")
    callback = f"{origin}/api/auth/{provider}/callback"
    if provider == "google":
        client_id = os.environ.get("GOOGLE_CLIENT_ID", "").strip()
        client_secret = os.environ.get("GOOGLE_CLIENT_SECRET", "").strip()
        return (
            GoogleLogin(client_id, client_secret, callback)
            if client_id and client_secret
            else None
        )
    app_id = os.environ.get("FACEBOOK_APP_ID", "").strip()
    app_secret = os.environ.get("FACEBOOK_APP_SECRET", "").strip()
    return (
        FacebookLogin(app_id, app_secret, callback) if app_id and app_secret else None
    )


class Credentials(BaseModel):
    email: str = Field(min_length=3, max_length=254)
    password: str = Field(min_length=1, max_length=256)


class Profile(BaseModel):
    email: str
    role: str


class AccountProfile(Profile):
    name: str | None
    phone: str | None


class TwoStepProfile(Profile):
    recovery_codes_left: int | None = None


class SignInResult(BaseModel):
    email: str | None = None
    role: str | None = None
    two_step_required: Literal[True] | None = None


def two_step_response() -> JSONResponse:
    return JSONResponse({"two_step_required": True}, status_code=202)


def require_origin(request: Request) -> None:
    origin = os.environ.get("APP_ORIGIN", "http://localhost:5173")
    if request.headers.get("origin") != origin:
        raise HTTPException(403, "Origin rejected")


def count_attempt(db: Session, key: str, window: datetime) -> int:
    query = insert(LoginLimit).values(client=key, window_start=window, attempts=1)
    return db.scalars(
        query.on_conflict_do_update(
            index_elements=[LoginLimit.client],
            set_={
                "window_start": func.greatest(LoginLimit.window_start, window),
                "attempts": case(
                    (LoginLimit.window_start < window, 1), else_=LoginLimit.attempts + 1
                ),
            },
        ).returning(LoginLimit.attempts)
    ).one()


def half_hour() -> datetime:
    now = datetime.now(UTC)
    return now.replace(minute=now.minute // 30 * 30, second=0, microsecond=0)


def failure_key(email: str) -> str:
    """The failed password sign-ins to one stripped, lowercase email."""
    return f"login-fail:{token_hash(email).hex()}"


def client_address(request: Request) -> str:
    """The address limits count by. One IPv6 visitor holds a whole /64 of them."""
    host = request.client.host if request.client else "unknown"
    try:
        address = ip_address(host)
    except ValueError:
        return host
    if isinstance(address, IPv6Address):
        if address.ipv4_mapped is None:
            return str(ip_network((int(address), 64), strict=False))
        return str(address.ipv4_mapped)
    return host


def rate_limit(
    db: Session,
    request: Request,
    *,
    account: str | None = None,
    assessment: bool = False,
    chat: bool = False,
    order: bool = False,
) -> None:
    client = client_address(request)
    limit = address_attempts
    if assessment:
        client = f"assessment:{client}"
        limit = 12
    elif chat:
        client = f"chat:{client}"
        limit = int(os.environ.get("TORI_CHAT_PER_MINUTE", "12"))
    window = datetime.now(UTC).replace(second=0, microsecond=0)
    minute = window
    if order:
        # As long as a card order keeps its stock; compose.prod.yaml sets the number.
        limit = int(os.environ.get("TORI_ORDERS_PER_HALF_HOUR", "0"))
        if not limit:
            return
        client = f"order:{client}"
        window = window.replace(minute=window.minute // 30 * 30)
    allowed = True
    if account is not None:
        digest = token_hash(normalize_email(account)).hex()
        allowed = count_attempt(db, f"{client}:{digest}", window) <= account_attempts
    # Repeats on a blocked account do not use up the shared address.
    if allowed:
        allowed = count_attempt(db, client, window) <= limit
    # Never wait here for rows of other requests: that could deadlock with them.
    expired = (
        select(LoginLimit.client)
        .where(
            LoginLimit.window_start < minute - timedelta(minutes=30),
            ~LoginLimit.client.startswith("smtp:hour:"),
        )
        .with_for_update(skip_locked=True)
    )
    db.execute(delete(LoginLimit).where(LoginLimit.client.in_(expired)))
    db.commit()
    if not allowed:
        message = (
            "Too many assessment requests"
            if assessment
            else "Too many questions"
            if chat
            else "Too many orders"
            if order
            else "Too many sign-in attempts"
        )
        wait = "1800" if order else "60"
        raise HTTPException(429, message, {"Retry-After": wait})


def token_hash(token: str) -> bytes:
    return hashlib.sha256(token.encode()).digest()


def two_step_limit(
    db: Session,
    request: Request,
    user_id: UUID,
    action: Literal["setup", "disable-password"],
) -> None:
    now = datetime.now(UTC)
    window = now.replace(minute=now.minute // 30 * 30, second=0, microsecond=0)
    minute = now.replace(second=0, microsecond=0)
    retry = 0
    if count_attempt(db, f"two-step:{action}:{user_id}", window) > 6:
        retry = 1800 - int((now - window).total_seconds())
    elif (
        count_attempt(
            db, f"two-step:{action}:address:{client_address(request)}", minute
        )
        > 30
    ):
        retry = 60 - now.second
    if retry:
        db.commit()
        raise HTTPException(
            429, {"code": "two_step_limited"}, {"Retry-After": str(retry)}
        )


def two_step_code_key(user_id: UUID) -> str:
    return f"two-step:code:{user_id}"


def clear_two_step_code_attempts(db: Session, user_id: UUID) -> None:
    db.execute(
        delete(LoginLimit).where(LoginLimit.client == two_step_code_key(user_id))
    )


def lock_two_step_address(db: Session, request: Request) -> str:
    address_key = f"two-step:code:address:{client_address(request)}"
    # Take this before any account or session locks on a code-checking route.
    db.execute(select(func.pg_advisory_xact_lock(15028, func.hashtext(address_key))))
    return address_key


def check_two_step_code(
    db: Session,
    address_key: str,
    user_id: UUID | None,
    check: Callable[[], bool] | None = None,
) -> bool:
    now = datetime.now(UTC)
    minute = now.replace(second=0, microsecond=0)
    limits = [(address_key, minute, 30, 60)]
    if user_id is not None:
        window = minute.replace(minute=minute.minute // 30 * 30)
        limits.insert(0, (two_step_code_key(user_id), window, 6, 1800))
    for key, window, limit, seconds in limits:
        attempts = db.scalar(
            select(LoginLimit.attempts).where(
                LoginLimit.client == key, LoginLimit.window_start == window
            )
        )
        if (attempts or 0) >= limit:
            retry = seconds - int((now - window).total_seconds())
            raise HTTPException(
                429, {"code": "two_step_limited"}, {"Retry-After": str(retry)}
            )
    if check is not None and check():
        return True
    for key, window, _, _ in limits:
        count_attempt(db, key, window)
    db.commit()
    return False


def two_step_challenge_hash(request: Request) -> bytes | None:
    token = request.cookies.get(two_step_cookie)
    browser = request.cookies.get(two_step_browser_cookie)
    if token and browser:
        return token_hash(f"{token}:{browser}")
    return None


def begin_two_step(
    db: Session, req: Request, res: Response, user: User, *, proved: bool = False
) -> bool:
    if enabled_factor(db, user) is None:
        return False
    old = two_step_challenge_hash(req)
    expired = (
        select(TwoStepChallenge.token_hash)
        .where(TwoStepChallenge.expires_at <= func.clock_timestamp())
        .order_by(TwoStepChallenge.expires_at)
        .limit(100)
        .with_for_update(skip_locked=True)
    )
    db.execute(delete(TwoStepChallenge).where(TwoStepChallenge.token_hash.in_(expired)))
    if old is not None:
        db.execute(
            delete(TwoStepChallenge).where(
                TwoStepChallenge.token_hash == old,
                TwoStepChallenge.user_id == user.id,
            )
        )
    token = secrets.token_urlsafe(32)
    browser = secrets.token_urlsafe(32)
    db.add(
        TwoStepChallenge(
            token_hash=token_hash(f"{token}:{browser}"),
            user_id=user.id,
            expires_at=datetime.now(UTC) + two_step_lifetime,
            password_proved=proved,
        )
    )
    db.commit()
    res.headers["Cache-Control"] = "no-store"
    for name, value in ((two_step_cookie, token), (two_step_browser_cookie, browser)):
        res.set_cookie(
            name,
            value,
            max_age=int(two_step_lifetime.total_seconds()),
            secure=True,
            httponly=True,
            samesite="lax",
        )
    return True


def end_guest_conversation(db: Session, request: Request) -> UUID | None:
    """The guest cookie outlives a sign-in; its conversation does not."""
    guest = request.cookies.get("__Host-tori-guest")
    if not guest:
        return None
    guest_id = db.scalar(
        update(GuestSession)
        .where(GuestSession.token_hash == token_hash(guest))
        .values(conversation=uuid4())
        .returning(GuestSession.id)
    )
    if guest_id is not None:
        db.execute(
            delete(AssistantExchange).where(AssistantExchange.guest_id == guest_id)
        )
    return guest_id


def end_guest_access(db: Session, request: Request) -> None:
    """The next person on this browser gets no guest orders or bookings. The guest
    row stays under a token nobody holds, so its mailed order links still work."""
    guest = request.cookies.get("__Host-tori-guest")
    if guest:
        db.execute(
            update(GuestSession)
            .where(GuestSession.token_hash == token_hash(guest))
            .values(token_hash=token_hash(secrets.token_urlsafe(32)))
        )
    grant = request.cookies.get("__Host-tori-order")
    if grant:
        db.execute(
            delete(OrderAccessGrant).where(
                OrderAccessGrant.token_hash == token_hash(grant)
            )
        )


def next_session_id(token: str) -> UUID:
    """The id of the session that a sign-in puts in the place of this one."""
    return UUID(bytes=token_hash(f"next:{token}")[:16])


def session_end(db: Session, token: str) -> datetime | None:
    """When an open session ends, or None once it has ended. It is open too when a
    sign-in replaced it and the browser never got the new cookie."""
    found = select(LoginSession.expires_at).where(
        or_(
            LoginSession.token_hash == token_hash(token),
            LoginSession.id == next_session_id(token),
        ),
        LoginSession.expires_at > func.now(),
    )
    return db.scalar(found)


def device_words(agent: str) -> tuple[str | None, str | None]:
    """The browser and system by name. The full text would single out a person."""

    def first(names: tuple[tuple[str, str], ...]) -> str | None:
        return next((name for sign, name in names if re.search(sign, agent)), None)

    return first(browsers), first(systems)


def note_use(db: Session, token: str) -> bool:
    """Whether the time was written: at most once a step, so most calls write nothing."""
    return (
        db.scalar(
            update(LoginSession)
            .where(
                LoginSession.token_hash == token_hash(token),
                LoginSession.last_used_at < func.clock_timestamp() - last_use_step,
            )
            .values(last_used_at=func.clock_timestamp())
            .returning(LoginSession.id)
        )
        is not None
    )


def issue_session(
    db: Session, req: Request, res: Response, user: User, *, proved: bool = False
) -> Profile:
    old_token = req.cookies.get(session_cookie)
    replaced = old_token is not None and db.scalar(
        delete(LoginSession)
        .where(LoginSession.token_hash == token_hash(old_token))
        .returning(LoginSession.expires_at > func.now())
    )
    ended = (
        old_token is not None and not replaced and session_end(db, old_token) is None
    )
    expires_at = datetime.now(UTC) + session_lifetime
    db.execute(
        delete(LoginSession).where(
            LoginSession.user_id == user.id, LoginSession.expires_at <= func.now()
        )
    )
    # The sessions go before the guest, as in a cart request; else the two can deadlock.
    guest_id = end_guest_conversation(db, req)
    if guest_id is not None:
        db.execute(delete(CartProposal).where(CartProposal.principal == guest_id))
        # What the shop still has to look at goes with the account from now on.
        db.execute(
            update(KnowledgeGap)
            .where(KnowledgeGap.guest_id == guest_id, KnowledgeGap.user_id.is_(None))
            .values(user_id=user.id)
        )
        # A browser forgets an expired session's cookie, so the guest ends with it,
        # a visit booked as a guest too: the account page (logoutHelp) says so.
        db.execute(
            update(GuestSession)
            .where(GuestSession.id == guest_id, GuestSession.expires_at > expires_at)
            .values(expires_at=expires_at)
        )
    if ended:
        # No guest starts beside a session cookie, so this one is from before the end.
        end_guest_access(db, req)
    token = secrets.token_urlsafe(32)
    browser, system = device_words(req.headers.get("user-agent", ""))
    db.add(
        LoginSession(
            id=next_session_id(old_token) if old_token and replaced else uuid4(),
            token_hash=token_hash(token),
            user_id=user.id,
            role=user.role,
            browser=browser,
            system=system,
            expires_at=expires_at,
            proved_at=func.now() if proved else None,
        )
    )
    profile = Profile(email=user.email, role=user.role)
    db.commit()
    res.headers["Cache-Control"] = "no-store"
    for name in (two_step_cookie, two_step_browser_cookie):
        if name in req.cookies:
            res.delete_cookie(name, secure=True, httponly=True, samesite="lax")
    res.set_cookie(
        session_cookie,
        token,
        max_age=int(session_lifetime.total_seconds()),
        secure=True,
        httponly=True,
        samesite="lax",
    )
    return profile


async def login_request(data: Credentials, req: Request) -> AsyncIterator[Credentials]:
    async with password_request(lambda db: rate_limit(db, req, account=data.email)):
        yield data


# `data` comes before `db` here and in the other password routes: its wait takes no turn.
@router.post(
    "/auth/login",
    response_model=SignInResult,
    response_model_exclude_none=True,
    dependencies=[Depends(require_origin)],
    responses={202: {"model": SignInResult}},
)
def login(
    data: Annotated[Credentials, Depends(login_request, scope="function")],
    req: Request,
    res: Response,
    db: Database,
) -> Profile | Response:
    email = normalize_email(data.email)
    # Counted for every address, known or not, so the cap reveals no account.
    failures, window = failure_key(email), half_hour()
    user = db.scalar(
        # FOR NO KEY UPDATE still serializes account writers, but lets reset queue.
        select(User)
        .where(func.lower(User.email) == email)
        .with_for_update(key_share=True)
    )
    # Taken for a missing account too, which has no row to lock: parallel
    # guesses then see each other's count either way.
    db.execute(select(func.pg_advisory_xact_lock(15025, func.hashtext(failures))))
    counted = db.scalar(
        select(LoginLimit.attempts).where(
            LoginLimit.client == failures, LoginLimit.window_start == window
        )
    )
    if (counted or 0) >= account_failures:
        wait = 1800 - int((datetime.now(UTC) - window).total_seconds())
        raise HTTPException(
            429, "Too many sign-in attempts", {"Retry-After": str(wait)}
        )
    stored_hash = user.password_hash if user else None
    valid, updated = passwords.verify_and_update(
        data.password, stored_hash or dummy_hash
    )
    if not valid or user is None or not user.active or not stored_hash:
        count_attempt(db, failures, window)
        db.commit()
        raise HTTPException(401, "Invalid credentials")
    if updated:
        user.password_hash = updated
    challenge = two_step_response()
    if begin_two_step(db, req, challenge, user, proved=True):
        return challenge
    return issue_session(db, req, res, user, proved=True)


@router.post(
    "/auth/two-step",
    dependencies=[Depends(require_origin)],
    response_model_exclude_none=True,
)
def complete_two_step(
    data: TwoStepCode, req: Request, res: Response, db: Database
) -> TwoStepProfile:
    address_key = lock_two_step_address(db, req)
    digest = two_step_challenge_hash(req)
    if digest is None:
        check_two_step_code(db, address_key, None)
        raise HTTPException(401, {"code": "two_step_expired"})
    user_id = db.scalar(
        select(TwoStepChallenge.user_id).where(
            TwoStepChallenge.token_hash == digest,
            TwoStepChallenge.expires_at > func.clock_timestamp(),
        )
    )
    user = db.get(User, user_id, with_for_update=True) if user_id is not None else None
    factor = enabled_factor(db, user) if user is not None and user.active else None
    challenge = db.scalar(
        select(TwoStepChallenge)
        .where(
            TwoStepChallenge.token_hash == digest,
            TwoStepChallenge.expires_at > func.clock_timestamp(),
        )
        .with_for_update()
    )
    if user is None or factor is None or challenge is None:
        check_two_step_code(db, address_key, None)
        raise HTTPException(401, {"code": "two_step_expired"})
    before = len(factor.recovery_hashes)
    if not check_two_step_code(
        db,
        address_key,
        user.id,
        lambda: accept_code(two_step_cipher(), factor, data.code.get_secret_value()),
    ):
        raise HTTPException(400, {"code": "two_step_invalid"})
    remaining = len(factor.recovery_hashes)
    proved = challenge.password_proved
    db.delete(challenge)
    profile = issue_session(db, req, res, user, proved=proved)
    return TwoStepProfile(
        email=profile.email,
        role=profile.role,
        recovery_codes_left=remaining if remaining < before else None,
    )


def current_user(request: Request, response: Response, db: Database) -> User:
    response.headers["Cache-Control"] = "no-store"
    token = request.cookies.get(session_cookie)
    if token is None:
        raise HTTPException(401, "Sign-in required")
    # Inside a caller's transaction the time is saved with its work; alone it is
    # saved here, because read-only pages never commit.
    alone = not db.in_transaction()
    user = db.scalar(
        select(User)
        .join(LoginSession, User.id == LoginSession.user_id)
        .where(
            LoginSession.token_hash == token_hash(token),
            LoginSession.expires_at > func.now(),
            LoginSession.role == User.role,
            User.active,
        )
    )
    if user is None:
        raise HTTPException(401, "Sign-in required")
    if note_use(db, token) and alone:
        db.commit()
    return user


@router.get("/me")
def me(user: Annotated[User, Depends(current_user)]) -> AccountProfile:
    return AccountProfile(
        email=user.email, role=user.role, name=user.name, phone=user.phone
    )


@router.post("/logout", status_code=204, dependencies=[Depends(require_origin)])
def logout(request: Request, db: Database) -> Response:
    digest = two_step_challenge_hash(request)
    if digest is not None:
        user_id = db.scalar(
            select(TwoStepChallenge.user_id).where(
                TwoStepChallenge.token_hash == digest
            )
        )
        if user_id is not None:
            db.get(User, user_id, with_for_update=True)
        db.execute(
            delete(TwoStepChallenge).where(TwoStepChallenge.token_hash == digest)
        )
    # The session goes before the guest, as in a cart request; else the two can deadlock.
    token = request.cookies.get(session_cookie)
    if token:
        db.execute(
            delete(LoginSession).where(LoginSession.token_hash == token_hash(token))
        )
    end_guest_conversation(db, request)
    end_guest_access(db, request)
    db.commit()
    response = Response(status_code=204)
    for cookie in (
        session_cookie,
        two_step_cookie,
        two_step_browser_cookie,
        "__Host-tori-guest",
        "__Host-tori-order",
    ):
        response.delete_cookie(cookie, secure=True, httponly=True, samesite="lax")
    return response


oauth_headers = {"Cache-Control": "no-store", "Referrer-Policy": "no-referrer"}


def oauth_user(db: Session, provider: str, subject: str) -> User | None:
    return db.scalar(
        select(User)
        .join(Identity)
        .where(Identity.provider == provider, Identity.subject == subject)
        .with_for_update(of=User)
    )


def register_oauth_identity(
    db: Session, provider: str, subject: str, email: str
) -> User | None:
    with db.begin_nested() as registration:
        user_id = db.scalar(
            insert(User)
            .values(email=email, email_verified_at=func.clock_timestamp())
            .on_conflict_do_nothing()
            .returning(User.id)
        )
        if user_id is None:
            return None
        linked = db.scalar(
            insert(Identity)
            .values(provider=provider, subject=subject, user_id=user_id)
            .on_conflict_do_nothing()
            .returning(Identity.user_id)
        )
        if linked is None:
            registration.rollback()
            return None
        user = db.get(User, user_id)
        assert user is not None
        return user


def oauth_error(
    code: LoginErrorCode, cookie_name: str | None = None
) -> RedirectResponse:
    response = RedirectResponse(
        f"/account/login?oauth_error={code}", status_code=303, headers=oauth_headers
    )
    if cookie_name is not None:
        response.delete_cookie(cookie_name, secure=True, httponly=True, samesite="lax")
    return response


def keep_signup_browser(request: Request, response: Response) -> str:
    """Mark this browser for social sign-up; tabs share one mark."""
    from tori.account_mail import proof_lifetime

    token = request.cookies.get(social_signup_cookie, "")
    if not re.fullmatch(r"[A-Za-z0-9_-]{43}", token):
        token = secrets.token_urlsafe(32)
    response.set_cookie(
        social_signup_cookie,
        token,
        max_age=int(proof_lifetime.total_seconds()),
        secure=True,
        httponly=True,
        samesite="lax",
    )
    return token


@router.get("/auth/providers")
def switched_on_providers() -> list[ProviderName]:
    """The names only: whether a provider is set up, nothing of its settings."""
    return [name for name in get_args(ProviderName) if login_provider(name)]


@router.get("/auth/{provider}/start")
def oauth_start(
    provider: ProviderName,
    request: Request,
    adapter: Annotated[LoginProvider | None, Depends(login_provider)],
    next: Literal["checkout"] | None = None,
) -> RedirectResponse:
    if adapter is None:
        return oauth_error("provider_unavailable")
    state, verifier = secrets.token_urlsafe(32), secrets.token_urlsafe(48)
    response = RedirectResponse(
        adapter.authorization_url(state, verifier),
        status_code=303,
        headers=oauth_headers,
    )
    response.set_cookie(
        f"__Host-tori-{provider}",
        f"{state}.{verifier}.{next or ''}",
        max_age=600,
        secure=True,
        httponly=True,
        samesite="lax",
    )
    # Set before the provider pages open, so callbacks of two tabs agree on it.
    keep_signup_browser(request, response)
    return response


@router.get("/auth/{provider}/callback")
def oauth_callback(
    provider: ProviderName,
    request: Request,
    db: Database,
    adapter: Annotated[LoginProvider | None, Depends(login_provider)],
    state: str | None = None,
    code: str | None = None,
    error: str | None = None,
) -> RedirectResponse:
    from tori.account import Mailbox
    from tori.account_mail import queue_proof, recipient_allowed

    cookie_name = f"__Host-tori-{provider}"
    expected, _, kept = request.cookies.get(cookie_name, "").partition(".")
    verifier, _, next = kept.partition(".")
    if (
        not verifier
        or not state
        or len(state) > 128
        or not secrets.compare_digest(expected.encode(), state.encode())
    ):
        return oauth_error("invalid_state")
    if error == "access_denied" or (not error and not code):
        return oauth_error("declined", cookie_name)
    if error or not code or len(code) > 4096:
        return oauth_error("provider_error", cookie_name)
    if adapter is None:
        return oauth_error("provider_unavailable", cookie_name)
    try:
        rate_limit(db, request)
    except HTTPException as exc:
        if exc.status_code != 429:
            raise
        return oauth_error("rate_limited", cookie_name)
    try:
        identity = adapter.exchange(code, verifier)
    except ProviderError as exc:
        return oauth_error(exc.code, cookie_name)
    user = oauth_user(db, provider, identity.subject)
    if user is None:
        try:
            email = Mailbox(email=identity.email or "").email
        except ValidationError:
            return oauth_error("email_missing", cookie_name)
        db.execute(
            update(MailProof)
            .where(
                MailProof.id.in_(
                    select(SocialSignupProof.proof_id).where(
                        SocialSignupProof.provider == provider,
                        SocialSignupProof.subject == identity.subject,
                    )
                ),
                MailProof.email != email,
                MailProof.used_at.is_(None),
            )
            .values(used_at=func.clock_timestamp())
        )
        if provider == "google" and identity.email_verified:
            user = register_oauth_identity(db, provider, identity.subject, email)
            if user is None:
                user = oauth_user(db, provider, identity.subject)
        if user is None:
            response = RedirectResponse(
                "/account/social-check", status_code=303, headers=oauth_headers
            )
            response.delete_cookie(
                cookie_name, secure=True, httponly=True, samesite="lax"
            )
            browser_token = keep_signup_browser(request, response)
            existing = db.scalar(select(User.id).where(func.lower(User.email) == email))
            if existing is not None:
                if recipient_allowed(db, email):
                    queue_proof(db, "social_existing", email)
            elif recipient_allowed(db, email):
                proof_id = queue_proof(
                    db,
                    "social_signup",
                    email,
                    path="/checkout" if next == "checkout" else None,
                )
                db.flush()
                db.add(
                    SocialSignupProof(
                        proof_id=proof_id,
                        provider=provider,
                        subject=identity.subject,
                        browser_token_hash=token_hash(browser_token),
                    )
                )
            db.commit()
            return response
    if not user.active:
        return oauth_error("account_unavailable", cookie_name)
    response = RedirectResponse(
        "/checkout" if next == "checkout" else "/",
        status_code=303,
        headers=oauth_headers,
    )
    response.delete_cookie(cookie_name, secure=True, httponly=True, samesite="lax")
    if begin_two_step(db, request, response, user):
        response.headers["Location"] = (
            "/account/two-step?next=checkout"
            if next == "checkout"
            else "/account/two-step"
        )
    else:
        issue_session(db, request, response, user)
    return response
