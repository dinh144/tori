from typing import Literal
from uuid import UUID

from sqlalchemy.orm import Session

from tori.models import AdminAuditEvent

AuditAction = Literal[
    "account.delete",
    "product.edit",
    "stock.receive",
    "stock.adjust",
    "role.change",
    "delivery.coverage",
    "delivery.fee",
    "delivery.fee_remove",
    "discount.policy",
    "discount.code",
    "journal.create",
    "journal.update",
    "journal.publish",
    "journal.unpublish",
    "journal.archive",
    "assistant.setting",
    "booking.action",
    "cash.delivery",
    "cash.pickup",
    "cash.refund",
    "csv.import",
    "category.create",
    "category.rename",
    "category.retire",
    "fit.withdraw",
    "order.collect",
    "order.handover",
    "order.serial",
    "photo.alt",
    "photo.reorder",
    "photo.retire",
    "photo.upload",
    "payment.checked",
    "payment.close",
    "payment.debit",
    "payment.refund_done",
    "payment.refund_retry",
    "pickup.slot",
    "repair.quote",
    "repair.work",
    "return.update",
    "reward.rule",
    "review.moderate",
    "shipment.deliver",
    "shipment.dispatch",
    "support.claim",
    "support.close",
    "support.hours",
    "support.reply",
    "transfer.update",
    "warranty.update",
    "workshop.day",
]


def audit_change(
    db: Session,
    actor_id: UUID,
    action: AuditAction,
    *,
    subject_id: UUID | int | str | None = None,
    store_id: int | None = None,
    note: str | None = None,
) -> None:
    db.add(
        AdminAuditEvent(
            actor_id=actor_id,
            action=action,
            subject_id=str(subject_id) if subject_id is not None else None,
            store_id=store_id,
            note=note,
        )
    )
