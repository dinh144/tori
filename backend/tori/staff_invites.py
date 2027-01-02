"""An administrator invites a person to the staff by a one-time link."""

import os
import secrets
from datetime import datetime
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy import delete, func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from tori.account import (
    LimitedProof,
    Mailbox,
    TokenBody,
    invalid_proof,
    lock_proof,
    proof_query,
)
from tori.account_mail import (
    invite_lifetime,
    paths,
    queue_proof,
    recipient_allowed,
    suppressed_recipient,
)
from tori.account_security import lock_account
from tori.admin_audit import Changes, audit_change, changed, store_names
from tori.auth import issue_session, passwords, rate_limit, token_hash
from tori.checkout import conflict
from tori.db import Database
from tori.fulfilment import mutation, staff_user
from tori.models import DeskRoleChange, MailProof, MailProofToken, StaffInvite, User
from tori.models import Session as LoginSession
from tori.staff_operations import (
    Reason,
    access_turn,
    end_invites,
    require_may_grant,
    require_staff_store,
)

router = APIRouter()
purpose = "staff_invite"


class InviteEdit(Mailbox):
    role: Literal["staff", "admin"]
    store_id: int | None = Field(default=None, gt=0, le=2_147_483_647)
    reason: Reason


class OpenInvite(BaseModel):
    id: UUID
    email: str
    role: str
    store_id: int | None
    expires_at: datetime


class NewInvite(BaseModel):
    # Only while no mail goes out, and only in this one answer.
    link: str | None


def offered(db: Session, role: str, store_id: int | None) -> Changes:
    return changed(None, {"role": role, "store": store_names(db, store_id)})


@router.get("/admin/staff-invites")
def open_invites(
    request: Request, response: Response, db: Database
) -> list[OpenInvite]:
    response.headers["Cache-Control"] = "no-store"
    with db.begin():
        staff_user(request, db, admin_only=True)
        rows = db.execute(
            select(
                MailProof.id,
                MailProof.email,
                StaffInvite.role,
                StaffInvite.store_id,
                MailProof.expires_at,
            )
            .join(StaffInvite, StaffInvite.proof_id == MailProof.id)
            .where(
                MailProof.used_at.is_(None),
                MailProof.expires_at > func.clock_timestamp(),
            )
            .order_by(StaffInvite.invited_at.desc(), MailProof.id)
        )
        return [OpenInvite.model_validate(dict(row._mapping)) for row in rows]


@router.post("/admin/staff-invites", status_code=201, dependencies=mutation)
def invite(
    data: InviteEdit, request: Request, response: Response, db: Database
) -> NewInvite:
    response.headers["Cache-Control"] = "no-store"
    rate_limit(db, request, account=data.email)
    with db.begin():
        access_turn(db)
        actor = staff_user(request, db, admin_only=True)
        require_may_grant(request, db, actor)
        require_staff_store(db, data.role, data.store_id)
        # Their role changes in the list of users, where the last one is guarded.
        if db.scalar(
            select(User.id).where(
                func.lower(User.email) == data.email, User.role != "customer"
            )
        ):
            raise conflict("already_staff")
        end_invites(db, MailProof.email == data.email)
        link = None
        if (
            os.environ.get("TORI_MAIL_ON") == "1"
            and os.environ.get("TORI_SMTP_CONFIGURED") == "1"
            and not suppressed_recipient(data.email)
        ):
            if not recipient_allowed(db, data.email, "invite"):
                raise HTTPException(429, "Too many requests", {"Retry-After": "1800"})
            proof_id = queue_proof(db, purpose, data.email)
        else:
            token = secrets.token_urlsafe(32)
            proof = MailProof(
                purpose=purpose,
                email=data.email,
                expires_at=func.clock_timestamp() + invite_lifetime,
            )
            db.add(proof)
            db.flush()
            proof_id = proof.id
            db.add(MailProofToken(token_hash=token_hash(token), proof_id=proof_id))
            origin = os.environ.get("APP_ORIGIN", "http://localhost:5173").rstrip("/")
            link = f"{origin}{paths[purpose]}#token={token}"
        db.flush()
        db.add(
            StaffInvite(
                proof_id=proof_id,
                role=data.role,
                store_id=data.store_id,
                reason=data.reason,
                invited_by=actor.id,
            )
        )
        audit_change(
            db,
            actor.id,
            "staff.invite",
            subject_id=proof_id,
            store_id=data.store_id,
            changes=offered(db, data.role, data.store_id),
            reason_ref=f"invite:{proof_id}",
        )
    return NewInvite(link=link)


@router.post(
    "/admin/staff-invites/{invite_id}/withdraw", status_code=204, dependencies=mutation
)
def withdraw(invite_id: UUID, request: Request, db: Database) -> Response:
    with db.begin():
        access_turn(db)
        actor = staff_user(request, db, admin_only=True)
        if not end_invites(db, StaffInvite.proof_id == invite_id):
            raise HTTPException(404, detail={"code": "invite_not_found"})
        ended = db.get_one(StaffInvite, invite_id)
        audit_change(
            db,
            actor.id,
            "staff.withdraw",
            subject_id=invite_id,
            store_id=ended.store_id,
            changes=offered(db, ended.role, ended.store_id),
        )
    return Response(status_code=204)


def record_join(db: Session, user: User, proof: MailProof) -> None:
    """The caller has the turn, the user row and the proof."""
    granted = db.get_one(StaffInvite, proof.id)
    proof.used_at = func.clock_timestamp()
    change = DeskRoleChange(
        user_id=user.id,
        actor_id=granted.invited_by,
        previous_role="customer",
        role=granted.role,
        store_id=granted.store_id,
        reason=granted.reason,
    )
    db.add(change)
    user.role, user.store_id = granted.role, granted.store_id
    db.flush()
    audit_change(
        db,
        user.id,
        "staff.join",
        subject_id=user.id,
        store_id=granted.store_id,
        changes={
            "role": ["customer", granted.role],
            **(
                {"store": [None, store_names(db, granted.store_id)]}
                if granted.store_id
                else {}
            ),
        },
        reason_ref=f"role:{change.id}",
    )


@router.post("/auth/staff-invite/new", status_code=204, dependencies=mutation)
def join_with_new_account(data: LimitedProof, db: Database) -> Response:
    """Starts no session, so whoever is signed in on this browser stays so."""
    if db.scalar(proof_query(data, purpose)) is None:
        raise invalid_proof()
    # Slow, so before the turn that everybody shares.
    password_hash = passwords.hash(data.password.get_secret_value())
    access_turn(db)
    proof = lock_proof(db, data, purpose)
    # The address stays unverified: the link may have come from an administrator.
    user_id = db.scalar(
        insert(User)
        .values(email=proof.email, password_hash=password_hash)
        .on_conflict_do_nothing()
        .returning(User.id)
    )
    if user_id is None:
        # Same answer as an old link: the page says to sign in first if there is
        # an account, whether or not there is one.
        raise invalid_proof()
    record_join(db, db.get_one(User, user_id), proof)
    db.commit()
    return Response(status_code=204, headers={"Cache-Control": "no-store"})


@router.post("/auth/staff-invite/join", status_code=204, dependencies=mutation)
def join_signed_in(data: TokenBody, request: Request, db: Database) -> Response:
    rate_limit(db, request)
    access_turn(db)
    user = lock_account(request, db)
    proof = lock_proof(db, data, purpose)
    if user.email.lower() != proof.email or user.role != "customer":
        raise invalid_proof()
    record_join(db, user, proof)
    # They carry the old role and would open nothing; this browser gets a new one.
    db.execute(delete(LoginSession).where(LoginSession.user_id == user.id))
    response = Response(status_code=204)
    issue_session(db, request, response, user)
    return response
