import secrets
from collections.abc import AsyncIterator
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, ConfigDict, Field, SecretStr, field_validator
from sqlalchemy import Select, delete, func, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from tori.account_mail import queue_proof, recipient_allowed
from tori.address import ascii_domain, normalize_email
from tori.auth import (
    SignInResult,
    begin_two_step,
    failure_key,
    issue_session,
    oauth_headers,
    password_request,
    passwords,
    rate_limit,
    register_oauth_identity,
    require_origin,
    session_cookie,
    social_signup_cookie,
    token_hash,
    two_step_response,
)
from tori.checkout import cash_phone, lock_login_user
from tori.db import Database
from tori.models import (
    LoginLimit,
    MailProof,
    MailProofToken,
    SocialSignupProof,
    User,
)
from tori.models import Session as LoginSession
from tori.two_step import enabled_factor, end_challenges

router = APIRouter(dependencies=[Depends(require_origin)])


class ProfileInput(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    name: str = Field(min_length=1, max_length=150)
    phone: str = Field(min_length=1, max_length=40)

    @field_validator("name")
    @classmethod
    def valid_name(cls, value: str) -> str:
        if "\x00" in value:
            raise ValueError("Text cannot contain NUL")
        return value

    @field_validator("phone")
    @classmethod
    def reachable(cls, value: str) -> str:
        if cash_phone(value) is None:
            raise ValueError("Enter one phone number")
        return value


@router.put("/me/profile", status_code=204, response_class=Response)
def save_profile(data: ProfileInput, request: Request, db: Database) -> Response:
    with db.begin():
        user = lock_login_user(request, db)
        if user is None or user.role != "customer":
            raise HTTPException(401, detail={"code": "customer_session_required"})
        user.name = data.name
        user.phone = data.phone
    return Response(status_code=204)


class Mailbox(BaseModel):
    email: str = Field(max_length=254)

    @field_validator("email")
    @classmethod
    def normalize(cls, value: str) -> str:
        email = normalize_email(value)
        local, separator, domain = email.partition("@")
        if (
            # Checked again here: lower-casing can lengthen it, as U+0130 does.
            len(email) > 254
            or not local
            or not separator
            or '"' in local
            or "@" in domain
            or "." not in domain
            or domain.endswith(".")
            or any(
                character.isspace() or not character.isprintable()
                for character in email
            )
        ):
            raise ValueError("Enter a valid email address")
        try:
            # The per-inbox mail cap keys on this form.
            dns_domain = ascii_domain(domain)
        except UnicodeError:
            raise ValueError("Enter a valid email address") from None
        # An ignored character after a final ".", such as U+034F, hides it above.
        if dns_domain.endswith("."):
            raise ValueError("Enter a valid email address")
        return email


class TokenBody(BaseModel):
    token: Annotated[SecretStr, Field(min_length=43, max_length=43)]


class NewPassword(BaseModel):
    password: Annotated[SecretStr, Field(min_length=12, max_length=256)]


class PasswordProof(TokenBody, NewPassword):
    pass


class SocialProof(TokenBody):
    model_config = ConfigDict(extra="forbid")


def invalid_proof() -> HTTPException:
    return HTTPException(400, detail={"code": "invalid_mail_proof"})


def proof_query(data: TokenBody, purpose: str) -> Select[MailProof]:
    return (
        select(MailProof)
        .join(MailProofToken)
        .where(
            MailProofToken.token_hash == token_hash(data.token.get_secret_value()),
            MailProof.purpose == purpose,
            MailProof.used_at.is_(None),
            MailProof.expires_at > func.clock_timestamp(),
        )
    )


def lock_proof(db: Session, data: TokenBody, purpose: str) -> MailProof:
    proof = db.scalar(proof_query(data, purpose).with_for_update(of=MailProof))
    if proof is None:
        raise invalid_proof()
    return proof


@router.post("/auth/social/confirm")
def confirm_social_signup(
    data: SocialProof, request: Request, response: Response, db: Database
) -> dict[str, bool]:
    rate_limit(db, request)
    response.headers.update(oauth_headers)
    proof = lock_proof(db, data, "social_signup")
    pending = db.get(SocialSignupProof, proof.id)
    if pending is None:
        raise invalid_proof()
    browser_token = request.cookies.get(social_signup_cookie)
    # Whoever started the sign-up owns the provider account; the mailbox owner may not.
    # Refuse before looking at accounts, so this answer says nothing about them.
    if browser_token is None or not secrets.compare_digest(
        token_hash(browser_token), pending.browser_token_hash
    ):
        raise HTTPException(409, detail={"code": "other_browser"})
    user = register_oauth_identity(
        db, pending.provider, pending.subject, normalize_email(proof.email)
    )
    if user is None:
        # Same answer as an old link: the address may belong to an account by now.
        raise invalid_proof()
    proof.used_at = func.clock_timestamp()
    issue_session(db, request, response, user)
    return {"signed_in": True}


def queue_or_discard(
    db: Session, purpose: str, email: str, *, keep: bool, user_id: UUID | None = None
) -> None:
    """Does the same work either way, so the time tells nobody who has an account."""
    attempt = db.begin_nested()
    queue_proof(db, purpose, email, user_id=user_id)
    db.flush()
    if keep:
        attempt.commit()
    else:
        attempt.rollback()


@router.post("/auth/email/signup", status_code=202)
def signup(
    data: Mailbox, request: Request, response: Response, db: Database
) -> dict[str, bool]:
    rate_limit(db, request, account=data.email)
    with db.begin():
        new = (
            db.scalar(select(User.id).where(func.lower(User.email) == data.email))
            is None
        )
        # Counted apart for an account, so nobody uses up the mail its owner asks for.
        if recipient_allowed(db, data.email, "mail" if new else "signup"):
            queue_or_discard(db, "verify", data.email, keep=new)
    response.headers["Cache-Control"] = "no-store"
    return {"accepted": True}


async def proof_request(
    data: PasswordProof, request: Request
) -> AsyncIterator[PasswordProof]:
    async with password_request(lambda db: rate_limit(db, request)):
        yield data


LimitedProof = Annotated[PasswordProof, Depends(proof_request, scope="function")]


@router.post("/auth/email/verify", status_code=204)
def verify(data: LimitedProof, db: Database) -> Response:
    with db.begin():
        proof = lock_proof(db, data, "verify")
        user_id = db.scalar(
            insert(User)
            .values(
                email=normalize_email(proof.email),
                email_verified_at=func.clock_timestamp(),
                password_hash=passwords.hash(data.password.get_secret_value()),
            )
            .on_conflict_do_nothing()
            .returning(User.id)
        )
        if user_id is None:
            raise invalid_proof()
        proof.used_at = func.clock_timestamp()
    return Response(status_code=204, headers={"Cache-Control": "no-store"})


@router.post("/auth/email/forgot", status_code=202, response_class=Response)
def forgot(data: Mailbox, request: Request, db: Database) -> Response:
    rate_limit(db, request, account=data.email)
    with db.begin():
        user_id = db.scalar(
            select(User.id)
            .where(
                func.lower(User.email) == data.email,
                User.active,
                User.password_hash.is_not(None),
            )
            # Serialize with deletion and password changes, without waiting for login.
            .with_for_update(read=True, key_share=True)
        )
        # Count every request, but never store a proof for an address without a user.
        if recipient_allowed(db, data.email, "reset"):
            keep = user_id is not None
            queue_or_discard(db, "reset", data.email, keep=keep, user_id=user_id)
    return Response(status_code=202, headers={"Cache-Control": "no-store"})


def set_password(db: Session, user: User, data: NewPassword) -> None:
    """The caller holds the user row. Links mailed before this stop working."""
    user.password_hash = passwords.hash(data.password.get_secret_value())
    end_challenges(db, user.id)
    db.execute(
        update(MailProof)
        .where(
            MailProof.purpose == "reset",
            MailProof.user_id == user.id,
            MailProof.used_at.is_(None),
        )
        .values(used_at=func.clock_timestamp())
    )


@router.post(
    "/auth/email/reset", status_code=204, responses={202: {"model": SignInResult}}
)
def reset(data: LimitedProof, request: Request, db: Database) -> Response:
    candidate = db.scalar(proof_query(data, "reset"))
    if candidate is None or candidate.user_id is None:
        raise invalid_proof()
    user = db.get(User, candidate.user_id, with_for_update=True)
    proof = lock_proof(db, data, "reset")
    email = normalize_email(proof.email)
    if user is None or not user.active or normalize_email(user.email) != email:
        raise invalid_proof()
    set_password(db, user, data)
    user.email_verified_at = user.email_verified_at or func.clock_timestamp()
    here = token_hash(request.cookies.get(session_cookie, ""))
    factor = enabled_factor(db, user)
    db.execute(
        delete(LoginSession).where(
            LoginSession.user_id == user.id,
            *([LoginSession.token_hash != here] if factor is None else []),
        )
    )
    # The owner proved the mailbox: guesses no longer lock them out.
    db.execute(delete(LoginLimit).where(LoginLimit.client == failure_key(email)))
    if factor is not None:
        challenge = two_step_response()
        begin_two_step(db, request, challenge, user, proved=True)
        return challenge
    response = Response(status_code=204)
    issue_session(db, request, response, user, proved=True)
    return response
