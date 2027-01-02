from collections.abc import Iterable, Mapping
from datetime import date, datetime
from os.path import commonprefix
from typing import Any, Literal
from uuid import UUID

from sqlalchemy import ColumnElement, Select, func, literal, select, union_all
from sqlalchemy.orm import Session

from tori.models import (
    AdminAuditEvent,
    Booking,
    ContentReport,
    DeskRoleChange,
    DeskStockMovement,
    DiscussionPost,
    FrameSerial,
    GroupRide,
    LaunchBuild,
    OrderHistory,
    Product,
    ProductTranslation,
    RepairQuote,
    ReturnClaim,
    ReviewChange,
    StaffInvite,
    Store,
    TradeIn,
)

AuditAction = Literal[
    "account.delete",
    "product.create",
    "product.edit",
    "sku.create",
    "sku.edit",
    "stock.receive",
    "stock.adjust",
    "store.update",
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
    "knowledge.answer",
    "knowledge.gap",
    "knowledge.skip",
    "launch.create",
    "launch.photo",
    "launch.open",
    "launch.close",
    "assistant.setting",
    "bank_transfer.close",
    "booking.action",
    "build.review",
    "question.answer",
    "post.moderate",
    "report.close",
    "cash.delivery",
    "cash.pickup",
    "cash.refund",
    "counter.sale",
    "repair.payment",
    "csv.import",
    "brand.create",
    "brand.update",
    "brand.retire",
    "brand.reactivate",
    "brand.delete",
    "category.create",
    "category.rename",
    "category.retire",
    "fit.withdraw",
    "hotspot.create",
    "hotspot.update",
    "hotspot.delete",
    "size_rule.save",
    "tag.create",
    "tag.update",
    "tag.retire",
    "tag.reactivate",
    "tag.delete",
    "order.collect",
    "order.handover",
    "order.ready",
    "order.serial",
    "photo.alt",
    "photo.reorder",
    "photo.retire",
    "photo.upload",
    "pickup.slot",
    "pre_owned.create",
    "pre_owned.update",
    "price.accept",
    "price.dismiss",
    "price.limits",
    "price.undo",
    "repair.quote",
    "repair.work",
    "refund.paid_by_hand",
    "refund.retry",
    "mail.retry",
    "return.approved",
    "return.completed",
    "return.exchanged",
    "return.received",
    "return.rejected",
    "return.requested",
    # Older entries, without the outcome.
    "return.update",
    "reward.offer",
    "reward.rule",
    "review.moderate",
    "ride.cancel",
    "ride.change",
    "ride.create",
    "service.edit",
    "service.create",
    "shipment.deliver",
    "shipment.dispatch",
    "shipment.miss",
    "staff.invite",
    "staff.join",
    "staff.lock",
    "staff.two_step_reset",
    "staff.unlock",
    "staff.withdraw",
    "support.claim",
    "support.release",
    "support.close",
    "support.hours",
    "support.reply",
    "till.close",
    "till.open",
    "trade_in.decline",
    "trade_in.quote",
    "transfer.update",
    # The simulated ride of a parcel, one name for each button.
    "trip.next",
    "trip.pause",
    "trip.resume",
    "trip.speed",
    "trip.start",
    "variant.barcode",
    "video.delete",
    "video.save",
    "warranty.request",
    "warranty.update",
    "workshop.day",
]


# What the log may keep of a change. Nothing a customer wrote, no name or customer address or
# number of a customer: the log is append-only, so a deletion could not remove it.
AuditField = Literal[
    "active",
    "address",
    "after_days",
    "alt_en",
    "alt_vi",
    "amount_vnd",
    "archived",
    "assembly",
    "assessment",
    "barcode",
    "body_en",
    "body_vi",
    "box_contents",
    "brand",
    "budget_points",
    "cap_bps",
    "capacity",
    "category",
    "closed",
    "chart",
    "closes_at",
    "colour",
    "condition_en",
    "condition_grade",
    "condition_vi",
    "counted_vnd",
    "cover",
    "cut_percent",
    "daily_nanodollars",
    "day",
    "description_en",
    "description_vi",
    "dimension",
    "enabled",
    "ends_at",
    "earn_vnd",
    "expected_vnd",
    "expires_days",
    "fee_vnd",
    "file",
    "finished",
    "fixed_vnd",
    "frame_serial",
    "friday",
    "handover",
    "hidden",
    "holidays",
    "intervals",
    "interface",
    "intro_en",
    "intro_vi",
    "item",
    "km",
    "lead_days",
    "left_out",
    "level",
    "lifecycle",
    "lot",
    "lowest_vnd",
    "max_percent",
    "max_vnd",
    "max_weight_grams",
    "map_url",
    "min_points",
    "min_vnd",
    "minutes",
    "minutes_worked",
    "monday",
    "model",
    "monthly_nanodollars",
    "name",
    "name_en",
    "name_vi",
    "on_hand",
    "opening_vnd",
    "outcome",
    "paused",
    "percent_bps",
    "photo_order",
    "points",
    "position",
    "poster_path",
    "price_vnd",
    "questions",
    "reason",
    "redeem_vnd",
    "reviewed",
    "retired",
    "rights_record",
    "role",
    "rows",
    "saturday",
    "serial",
    "service_days",
    "services",
    "size",
    "sizes",
    "sku",
    "skus",
    "source_url",
    "speed",
    "stackable",
    "starts_at",
    "state",
    "step",
    "store",
    "sunday",
    "tags",
    "thursday",
    "title_en",
    "title_vi",
    "total_vnd",
    "tuesday",
    "unit_code",
    "variant",
    "version",
    "warranty_months",
    "wednesday",
    "weight_grams",
]
# [before, after], or only [value] for what is new or belongs to the change.
Changes = dict[AuditField, list[Any]]
Names = dict[str, str]
longest = 120


def shortened(values: list[Any]) -> list[Any]:
    """Long texts lose what is far from their first difference."""
    texts = [value for value in values if isinstance(value, str)]
    if max(map(len, texts), default=0) <= longest:
        return values
    start = max(0, len(commonprefix(texts)) - 20) if len(texts) == 2 else 0
    return [
        f"{'…' * (start > 0)}{value[start : start + longest]}"
        f"{'…' * (len(value) > start + longest)}"
        if isinstance(value, str)
        else value
        for value in values
    ]


def stored(value: Any) -> Any:
    return value.isoformat() if isinstance(value, date | datetime) else value


def changed(
    before: Mapping[AuditField, Any] | None, after: Mapping[AuditField, Any]
) -> Changes:
    """What differs; everything that is set when there was nothing before."""
    if before is None:
        return {
            field: shortened([stored(value)])
            for field, value in after.items()
            if value not in (None, "")
        }
    return {
        field: shortened([stored(before[field]), stored(value)])
        for field, value in after.items()
        if before[field] != value
    }


def fields(row: object, *names: AuditField) -> dict[AuditField, Any]:
    return {name: getattr(row, name) for name in names}


def named(row: Any) -> Names | None:
    """Both names of a row; a delivery area may have none yet."""
    if not (row.name_vi or row.name_en):
        return None
    return {"vi": row.name_vi or row.name_en, "en": row.name_en or row.name_vi}


def product_names(db: Session, product_id: int, sku: str | None = None) -> Names:
    copy = {
        locale: name
        for locale, name in db.execute(
            select(ProductTranslation.locale, ProductTranslation.name).where(
                ProductTranslation.product_id == product_id
            )
        )
    }
    spare = next(iter(copy.values()), None) or db.get_one(Product, product_id).slug
    return {
        locale: (copy.get(locale) or spare) + (f" ({sku})" if sku else "")
        for locale in ("vi", "en")
    }


def store_names(db: Session, store_id: int | None) -> Names | None:
    return named(db.get_one(Store, store_id)) if store_id is not None else None


def audit_change(
    db: Session,
    actor_id: UUID,
    action: AuditAction,
    *,
    subject_id: UUID | int | str | None = None,
    store_id: int | None = None,
    order_id: UUID | None = None,
    details: dict[str, int | None] | None = None,
    target: Names | str | None = None,
    changes: Changes | None = None,
    reason_ref: str | None = None,
) -> None:
    """`target` is the name of the subject now, never that of a person. `reason_ref`
    says where staff's reason stands (see `reasons`), which a deletion clears there."""
    db.add(
        AdminAuditEvent(
            actor_id=actor_id,
            action=action,
            subject_id=str(subject_id) if subject_id is not None else None,
            store_id=store_id,
            order_id=order_id,
            details=details,
            target={"vi": target, "en": target} if isinstance(target, str) else target,
            # Empty says that nothing had a value; NULL, that nobody recorded it.
            changes=changes or {},
            reason_ref=reason_ref,
        )
    )


def reason_query(row: AdminAuditEvent) -> Select[Any] | None:
    kind, _, key = (row.reason_ref or "").partition(":")
    subject = row.subject_id or ""
    reason: Any
    where: tuple[ColumnElement[bool], ...]
    if kind == "order":
        reason = func.coalesce(
            OrderHistory.details["reason"].astext, OrderHistory.details["note"].astext
        )
        where = (OrderHistory.order_id == row.order_id, OrderHistory.operation == key)
    elif kind == "stock":
        revision, _, lot = key.partition(":")
        reason = DeskStockMovement.reason
        where = (
            DeskStockMovement.store_id == row.store_id,
            DeskStockMovement.variant_id == int(subject),
            DeskStockMovement.lot == lot,
            DeskStockMovement.revision == int(revision),
        )
    elif kind == "role":
        reason, where = DeskRoleChange.reason, (DeskRoleChange.id == int(key),)
    elif kind == "invite":
        reason, where = StaffInvite.reason, (StaffInvite.proof_id == UUID(key),)
    elif kind == "review":
        reason, where = ReviewChange.reason, (ReviewChange.id == int(key),)
    elif kind == "serial":
        reason, where = FrameSerial.reason, (FrameSerial.id == int(key),)
    elif kind == "return":
        reason, where = (
            ReturnClaim.inspection_reason,
            (ReturnClaim.id == UUID(subject),),
        )
    elif kind == "quote":
        reason = RepairQuote.reason
        where = (
            RepairQuote.assessment_id == UUID(subject),
            RepairQuote.version == int(key),
        )
    elif kind == "build":
        reason = LaunchBuild.reason
        where = (
            LaunchBuild.id == UUID(subject),
            LaunchBuild.reviewed_at == datetime.fromisoformat(key),
        )
    elif kind == "ride":
        reason, where = GroupRide.cancel_reason, (GroupRide.id == UUID(subject),)
    elif kind == "post":
        reason = DiscussionPost.moderation_reason
        where = (
            DiscussionPost.id == UUID(subject),
            DiscussionPost.moderated_at == datetime.fromisoformat(key),
        )
    elif kind == "report":
        report, _, moment = key.partition(":")
        reason = ContentReport.decision_reason
        where = (
            ContentReport.id == UUID(report),
            ContentReport.decided_at == datetime.fromisoformat(moment),
        )
    # These two keep one reason only: a later step replaces it, and it is not shown here.
    elif kind == "booking":
        reason = Booking.reason
        where = (Booking.id == UUID(subject), Booking.revision == int(key))
    elif kind in ("trade", "trade-proposal"):
        reason = TradeIn.note if kind == "trade" else TradeIn.proposed_note
        where = (TradeIn.id == UUID(subject), TradeIn.revision == int(key))
    else:  # Written by a newer release.
        return None
    return select(literal(row.id), reason).where(*where)


def reasons(db: Session, rows: Iterable[AdminAuditEvent]) -> dict[int, str]:
    queries = [query for row in rows if (query := reason_query(row)) is not None]
    if not queries:
        return {}
    return {
        event: reason for event, reason in db.execute(union_all(*queries)) if reason
    }
