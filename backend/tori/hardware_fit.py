import json
from datetime import date
from decimal import Decimal
from hashlib import sha256
from typing import Annotated, Literal

from fastapi import APIRouter
from pydantic import BaseModel, ConfigDict, Field, StringConstraints, ValidationError
from sqlalchemy import Select, select, true, tuple_
from sqlalchemy.orm import Session

from tori.availability import on_show
from tori.db import Database
from tori.models import HardwareFitEvidence, Inventory, Product, Variant, unverified_lot

router = APIRouter()
Reference = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)
]
Interface = Literal["handlebar_clamp", "seatpost_clamp", "pedal_thread", "valve"]
Result = Literal["fits", "does_not_fit", "unknown"]


class Source(BaseModel):
    kind: Literal["measurement", "supplier_specification"]
    reference: Reference
    recorded_on: date


class Length(BaseModel):
    value: Annotated[Decimal, Field(gt=0, allow_inf_nan=False)]
    unit: Literal["mm", "cm", "in"]

    def mm(self) -> Decimal:
        return (
            self.value
            * {"mm": Decimal(1), "cm": Decimal(10), "in": Decimal("25.4")}[self.unit]
        )


class Clamp(BaseModel):
    kind: Literal["clamp"]
    diameter: Length
    minimum: Length
    maximum: Length


class Standard(BaseModel):
    kind: Literal["standard"]
    host_standard: Literal["9/16-20", "1/2-20", "presta", "schrader", "dunlop"]
    attachment_standard: Literal["9/16-20", "1/2-20", "presta", "schrader", "dunlop"]


class Evidence(BaseModel):
    model_config = ConfigDict(extra="forbid")

    dimensions: Annotated[Clamp | Standard, Field(discriminator="kind")]
    host_source: Source
    attachment_source: Source
    # Evidence that covers clearance, adapters and other conditions of this exact pair.
    installation_source: Source | None = None
    curated_conflict: Reference | None = None


class Check(BaseModel):
    host_sku: Reference
    attachment_sku: Reference
    interface: Interface
    host_lot: Reference | None = None
    attachment_lot: Reference | None = None


class Decision(BaseModel):
    result: Result
    reason: str
    evidence_id: int | None = None
    sources: list[Source] = Field(default_factory=list)


class FitPair(BaseModel):
    units: dict[int, str]
    digest: str


def active_variants() -> Select[Variant]:
    return (
        select(Variant)
        .join(Product, Product.id == Variant.product_id)
        .where(Variant.archived.is_(False), Product.lifecycle == "active")
        .execution_options(populate_existing=True)
    )


def latest_evidence(
    host: Variant,
    attachment: Variant,
    interface: str,
    host_lot: str,
    attachment_lot: str,
) -> Select[HardwareFitEvidence]:
    return (
        select(HardwareFitEvidence)
        .where(
            HardwareFitEvidence.host_variant_id == host.id,
            HardwareFitEvidence.attachment_variant_id == attachment.id,
            HardwareFitEvidence.host_revision == host.revision,
            HardwareFitEvidence.attachment_revision == attachment.revision,
            HardwareFitEvidence.interface == interface,
            HardwareFitEvidence.host_lot == host_lot,
            HardwareFitEvidence.attachment_lot == attachment_lot,
        )
        .order_by(HardwareFitEvidence.id.desc())
        .limit(1)
        .execution_options(populate_existing=True)
    )


def recorded_lots(db: Session, units: dict[int, str]) -> bool:
    return set(
        db.execute(
            select(Inventory.variant_id, Inventory.lot)
            .where(tuple_(Inventory.variant_id, Inventory.lot).in_(units.items()))
            .distinct()
        ).tuples()
    ) == set(units.items())


def fit_pairs(
    db: Session, pins: set[str], variants_locked: set[int] | None = None
) -> dict[str, FitPair]:
    ids = {
        int(pin)
        for pin in pins
        if pin.isascii()
        and pin.isdecimal()
        and len(pin) <= 10
        and 0 < int(pin) <= 2_147_483_647
        and str(int(pin)) == pin
    }
    if not ids:
        return {}
    query = (
        select(HardwareFitEvidence)
        .where(HardwareFitEvidence.id.in_(ids))
        .order_by(HardwareFitEvidence.id)
        .execution_options(populate_existing=True)
    )
    pairs = {}
    for record in db.scalars(
        query.with_for_update(read=True) if variants_locked is not None else query
    ):
        if (
            not record.host_lot
            or not record.attachment_lot
            or unverified_lot in (record.host_lot, record.attachment_lot)
        ):
            continue
        units = {
            record.host_variant_id: record.host_lot,
            record.attachment_variant_id: record.attachment_lot,
        }
        if variants_locked is not None and not units.keys() <= variants_locked:
            continue
        variants = {
            row.id: row
            for row in db.scalars(active_variants().where(Variant.id.in_(units)))
        }
        host = variants.get(record.host_variant_id)
        attachment = variants.get(record.attachment_variant_id)
        if host is None or attachment is None or len(units) != 2:
            continue
        latest = db.scalar(
            latest_evidence(
                host,
                attachment,
                record.interface,
                record.host_lot,
                record.attachment_lot,
            )
        )
        if (
            latest is None
            or latest.id != record.id
            or evaluate(record).result != "fits"
        ):
            continue
        if recorded_lots(db, units):
            digest = sha256(
                json.dumps(
                    [
                        record.id,
                        record.interface,
                        record.host_variant_id,
                        record.host_revision,
                        record.host_lot,
                        record.attachment_variant_id,
                        record.attachment_revision,
                        record.attachment_lot,
                        record.evidence,
                    ],
                    sort_keys=True,
                ).encode()
            ).hexdigest()
            pairs[str(record.id)] = FitPair(units=units, digest=digest)
    return pairs


def check_hardware(db: Session, check: Check, *, public: bool = True) -> Decision:
    """Staff and the owner of a bike also get an answer when it is not published."""
    variants = {
        row.sku: row
        for row in db.scalars(
            active_variants().where(
                Variant.sku.in_([check.host_sku, check.attachment_sku]),
                on_show() if public else true(),
            )
        )
    }
    host = variants.get(check.host_sku)
    attachment = variants.get(check.attachment_sku)
    if host is None or attachment is None or host.id == attachment.id:
        return Decision(result="unknown", reason="distinct_active_variants_required")
    return check_variant_pair(db, check, host, attachment)


def check_variant_pair(
    db: Session, check: Check, host: Variant, attachment: Variant
) -> Decision:
    if (
        not check.host_lot
        or not check.attachment_lot
        or unverified_lot in (check.host_lot, check.attachment_lot)
        or not recorded_lots(
            db, {host.id: check.host_lot, attachment.id: check.attachment_lot}
        )
    ):
        return Decision(result="unknown", reason="exact_stock_lots_required")
    record = db.scalar(
        latest_evidence(
            host, attachment, check.interface, check.host_lot, check.attachment_lot
        )
    )
    if record is None:
        return Decision(result="unknown", reason="no_evidence_for_current_revisions")
    return evaluate(record)


def evaluate(record: HardwareFitEvidence) -> Decision:
    if record.withdrawn_at is not None:
        return Decision(result="unknown", reason="evidence_withdrawn")
    try:
        evidence = Evidence.model_validate(record.evidence)
    except ValidationError:
        return Decision(result="unknown", reason="invalid_recorded_evidence")

    sources = [evidence.host_source, evidence.attachment_source]
    if evidence.installation_source:
        sources.append(evidence.installation_source)

    def decision(result: Result, reason: str) -> Decision:
        return Decision(
            result=result, reason=reason, evidence_id=record.id, sources=sources
        )

    dimensions = evidence.dimensions
    if isinstance(dimensions, Clamp) and record.interface in {
        "handlebar_clamp",
        "seatpost_clamp",
    }:
        low, high = dimensions.minimum.mm(), dimensions.maximum.mm()
        if low > high:
            return decision("unknown", "invalid_recorded_range")
        matches = low <= dimensions.diameter.mm() <= high
    elif isinstance(dimensions, Standard) and record.interface in {
        "pedal_thread",
        "valve",
    }:
        standards = (
            {"9/16-20", "1/2-20"}
            if record.interface == "pedal_thread"
            else {"presta", "schrader", "dunlop"}
        )
        if {dimensions.host_standard, dimensions.attachment_standard} - standards:
            return decision("unknown", "evidence_for_different_interface")
        matches = dimensions.host_standard == dimensions.attachment_standard
    else:
        return decision("unknown", "evidence_for_different_interface")
    if evidence.curated_conflict and evidence.installation_source:
        return decision("does_not_fit", evidence.curated_conflict)
    if not matches:
        return decision("does_not_fit", "interface_mismatch")
    if evidence.installation_source is None:
        return decision("unknown", "installation_clearance_unverified")
    if evidence.installation_source.kind != "measurement":
        return decision("unknown", "installation_measurement_required")
    return decision("fits", "interface_and_installation_verified")


@router.post("/fit/check")
def hardware_fit(check: Check, db: Database) -> Decision:
    return check_hardware(db, check)
