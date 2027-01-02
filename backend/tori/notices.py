"""The notices behind the bell: a kind and the record it is about, never words.

`note` runs in the transaction of the event. A new kind is one more name in `Kind`
and its words and link in frontend/src/notices.tsx.
"""

import os
from typing import Literal
from uuid import UUID, uuid4

from sqlalchemy import delete, func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from tori import push
from tori.models import Notice, Order, OrderClaim, OutboxJob, PushSubscription, User
from tori.models import Session as LoginSession

kept = 50
Kind = Literal[
    "order_confirmed",
    "order_shipped",
    "order_delivered",
    "order_returned",
    "order_ready",
    "order_missed",
    "order_not_delivered",
    "order_fit_withdrawn",
    "warranty_answer",
    "support_reply",
    "repair_quote",
    "trade_in_answer",
    "build_approved",
    "build_refused",
]
# The mails of an order that are news to its owner; the other jobs are work.
order_mail_notices: dict[str, Kind] = {
    "confirm_order": "order_confirmed",
    "notify_shipped": "order_shipped",
    "notify_shipped_simulated": "order_shipped",
    "notify_delivered": "order_delivered",
    "notify_returned": "order_returned",
    "invite_pickup": "order_ready",
    "notify_missed": "order_missed",
    "notify_not_delivered": "order_not_delivered",
    "notify_fit_withdrawal": "order_fit_withdrawn",
    "notify_warranty": "warranty_answer",
}


def note(
    db: Session,
    user_id: UUID,
    kind: Kind,
    reference: UUID | None,
    *,
    replace: bool = True,
) -> UUID | None:
    """Tell a customer. Parcel events keep separate notices so each can be opened.

    Nothing is flushed: the event may be half written. And `user_id` has no foreign
    key: its check would wait for the customer, who may be waiting for the row that
    the store holds.
    """
    with db.no_autoflush:
        customer = select(User.id).where(
            User.id == user_id, User.role == "customer", User.active
        )
        if db.scalar(customer) is None:
            return None
        theirs = Notice.user_id == user_id
        if replace:
            db.execute(
                delete(Notice).where(
                    theirs, Notice.kind == kind, Notice.reference == reference
                )
            )
        # Room for this one among the newest.
        old = (
            select(Notice.id)
            .where(theirs)
            .order_by(Notice.created_at.desc(), Notice.id)
            .offset(kept - 1)
        )
        db.execute(delete(Notice).where(Notice.id.in_(old)))
        notice_id = uuid4()
        db.add(Notice(id=notice_id, user_id=user_id, kind=kind, reference=reference))
        return notice_id


push_kinds: set[str] = {
    "order_confirmed",
    "order_shipped",
    "order_delivered",
    "order_ready",
}


def note_order(db: Session, order: Order, job: str, suffix: str = "") -> None:
    """The notice that goes with a mail of an order, for the account that owns it."""
    if kind := order_mail_notices.get(job):
        with db.no_autoflush:
            claim = db.get(OrderClaim, order.id)
        user_id = claim.user_id if claim else order.principal
        parcel = bool(suffix) and kind in {"order_shipped", "order_delivered"}
        notice_id = note(db, user_id, kind, order.id, replace=not parcel)
        if (
            notice_id is None
            or kind not in push_kinds
            or os.environ.get("TORI_ORDER_PUSH_ENABLED") != "1"
        ):
            return
        # A device that opts in later should never receive this event.
        with db.no_autoflush:
            recipients = [
                str(identifier)
                for identifier in db.scalars(
                    select(PushSubscription.id)
                    .join(LoginSession, LoginSession.id == PushSubscription.session_id)
                    .where(
                        PushSubscription.user_id == user_id,
                        LoginSession.user_id == user_id,
                        LoginSession.role == "customer",
                        LoginSession.expires_at > func.clock_timestamp(),
                    )
                    .order_by(PushSubscription.id)
                    .limit(push.max_subscriptions)
                )
            ]
        if not recipients:
            return
        db.execute(
            insert(OutboxJob)
            .values(
                operation_key=f"push:{order.id}:{kind}{suffix}",
                kind=f"push_{kind}",
                order_id=order.id,
                payload={
                    "notice_id": str(notice_id),
                    "user_id": str(user_id),
                    "pending_subscriptions": recipients,
                },
            )
            .on_conflict_do_nothing()
        )
