"""The notices behind the bell: a kind and the record it is about, never words.

`note` runs in the transaction of the event. A new kind is one more name in `Kind`
and its words and link in frontend/src/notices.tsx.
"""

from typing import Literal
from uuid import UUID, uuid4

from sqlalchemy import delete, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from tori.models import Notice, Order, OrderClaim, OutboxJob, User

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


def note(db: Session, user_id: UUID, kind: Kind, reference: UUID | None) -> UUID | None:
    """Tell a customer. Another notice of the same thing takes the place of the old.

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


def note_order(db: Session, order: Order, job: str) -> None:
    """The notice that goes with a mail of an order, for the account that owns it."""
    if kind := order_mail_notices.get(job):
        with db.no_autoflush:
            claim = db.get(OrderClaim, order.id)
        user_id = claim.user_id if claim else order.principal
        notice_id = note(db, user_id, kind, order.id)
        if notice_id is not None and kind in push_kinds:
            db.execute(
                insert(OutboxJob)
                .values(
                    operation_key=f"push:{order.id}:{kind}",
                    kind=f"push_{kind}",
                    order_id=order.id,
                    payload={"notice_id": str(notice_id), "user_id": str(user_id)},
                )
                .on_conflict_do_nothing()
            )
