"""Inspected pre-owned bikes for resale: each bike gets a unique code and status."""

import hashlib
import re
import secrets
from datetime import datetime
from typing import Annotated, Any, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request, Response
from pydantic import BaseModel, ConfigDict, Field, StringConstraints
from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, aliased

from tori.admin import (
    ListCode,
    has_unrestored_sale,
    locked_category,
    require_sale_ready,
)
from tori.admin_audit import AuditField, audit_change, changed
from tori.admin_products import (
    Code,
    Grams,
    Price,
    check_code,
    require_price_confirmation,
)
from tori.auth import require_origin
from tori.checkout import conflict
from tori.db import Database
from tori.fulfilment import require_store, staff_user
from tori.models import (
    Bike,
    Brand,
    Inventory,
    PreOwnedBike,
    Product,
    ProductFinish,
    ProductPhoto,
    ProductTranslation,
    Store,
    TradeIn,
    Variant,
)
from tori.rates import database_time
from tori.trade_in_credit import old_bike_receipts
from tori.warranty import Serial

router = APIRouter(prefix="/admin/pre-owned")
mutation = [Depends(require_origin)]

ConditionGrade = Literal["like_new", "good", "fair"]
CheckRating = Literal["excellent", "good", "fair", "replaced"]
PreOwnedStatus = Literal["all", "available", "sold", "draft", "archived"]

Words = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]
NameText = Annotated[Words, StringConstraints(max_length=180)]
DescriptionText = Annotated[
    str, StringConstraints(strip_whitespace=True, max_length=5_000)
]
OptionText = Annotated[Words, StringConstraints(max_length=60, pattern=r"^[^\x00]*$")]
ConditionNote = Annotated[Words, StringConstraints(max_length=1_000)]


class InspectionChecks(BaseModel):
    model_config = ConfigDict(extra="forbid")

    frame: CheckRating
    brakes: CheckRating
    drivetrain: CheckRating
    wheels: CheckRating
    tyres: CheckRating


class PreOwnedCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    trade_in_id: UUID | None = None
    store_id: int = Field(gt=0, le=2_147_483_647)
    unit_code: Code | None = None
    category: str = Field(min_length=1, max_length=80)
    brand_code: ListCode | None = None
    name_vi: NameText
    name_en: NameText
    description_vi: DescriptionText = ""
    description_en: DescriptionText = ""
    size: OptionText
    colour: OptionText
    price_vnd: Price | None = None
    weight_grams: Grams | None = None
    condition_grade: ConditionGrade
    condition_vi: ConditionNote
    condition_en: ConditionNote
    inspection_checks: InspectionChecks
    frame_serial: Serial | None = None
    warranty_months: int = Field(default=6, ge=0, le=36)
    publish: bool = False


class PreOwnedUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    revision: int = Field(ge=1)
    product_revision: int | None = Field(default=None, ge=1)
    sku_revision: int | None = Field(default=None, ge=1)
    big_change: bool = False
    name_vi: NameText | None = None
    name_en: NameText | None = None
    description_vi: DescriptionText | None = None
    description_en: DescriptionText | None = None
    price_vnd: Price | None = None
    weight_grams: Grams | None = None
    condition_grade: ConditionGrade | None = None
    condition_vi: ConditionNote | None = None
    condition_en: ConditionNote | None = None
    inspection_checks: InspectionChecks | None = None
    frame_serial: Serial | None = None
    warranty_months: int | None = Field(default=None, ge=0, le=36)
    lifecycle: Literal["draft", "active", "archived"] | None = None


class PreOwnedAdminView(BaseModel):
    id: UUID
    unit_code: str
    slug: str
    store_id: int
    trade_in_id: UUID | None
    category: str
    brand_code: str | None
    name_vi: str
    name_en: str
    description_vi: str
    description_en: str
    size: str
    colour: str
    price_vnd: int | None
    weight_grams: int | None
    lifecycle: str
    on_hand: int
    held: int
    available: int
    sold: bool
    condition_grade: ConditionGrade
    condition_vi: str
    condition_en: str
    inspection_checks: InspectionChecks
    frame_serial: str | None
    warranty_months: int
    inspected_at: datetime
    revision: int
    product_revision: int
    sku_revision: int
    photo_count: int


def pre_owned_facts(
    row: PreOwnedBike,
    product: Product,
    variant: Variant,
    tr_vi: ProductTranslation,
    tr_en: ProductTranslation,
) -> dict[AuditField, Any]:
    return {
        "unit_code": row.unit_code,
        "name_vi": tr_vi.name,
        "name_en": tr_en.name,
        "description_vi": tr_vi.description,
        "description_en": tr_en.description,
        "price_vnd": variant.price_vnd,
        "weight_grams": variant.weight_grams,
        "condition_grade": row.condition_grade,
        "condition_vi": row.condition_vi,
        "condition_en": row.condition_en,
        "frame_serial": row.frame_serial,
        "warranty_months": row.warranty_months,
        "lifecycle": product.lifecycle,
    }


def generate_unit_code(db: Session, now: datetime) -> str:
    prefix = f"TI-{now:%y}-"
    for _ in range(20):
        candidate = prefix + secrets.token_hex(3).upper()
        taken_variant = db.scalar(
            select(Variant.id)
            .where(
                or_(
                    func.lower(Variant.sku) == candidate.lower(),
                    func.lower(Variant.barcode) == candidate.lower(),
                )
            )
            .limit(1)
        )
        taken_resale = db.scalar(
            select(PreOwnedBike.id)
            .where(func.lower(PreOwnedBike.unit_code) == candidate.lower())
            .limit(1)
        )
        if taken_variant is None and taken_resale is None:
            return candidate
    raise HTTPException(503, detail={"code": "unit_code_unavailable"})


def unique_slug(db: Session, unit_code: str) -> str:
    stem = re.sub(r"[^a-z0-9]+", "-", unit_code.lower()).strip("-") or "bike"
    base = f"pre-owned-{stem}"[:90].rstrip("-")
    candidate = base
    suffix = 1
    while (
        db.scalar(select(Product.id).where(Product.slug == candidate).limit(1))
        is not None
        or db.scalar(select(Bike.id).where(Bike.slug == candidate).limit(1)) is not None
    ):
        suffix += 1
        tail = f"-{suffix}"
        candidate = f"{base[: 100 - len(tail)]}{tail}"
    return candidate


def to_admin_view(
    row: PreOwnedBike,
    product: Product,
    variant: Variant,
    tr_vi: ProductTranslation,
    tr_en: ProductTranslation,
    on_hand: int,
    held: int,
    unrestored_sale: bool,
    photo_count: int,
) -> PreOwnedAdminView:
    available = max(0, on_hand - held)
    sold = on_hand == 0 and unrestored_sale
    grade: ConditionGrade = (
        "like_new"
        if row.condition_grade == "like_new"
        else "good"
        if row.condition_grade == "good"
        else "fair"
    )
    return PreOwnedAdminView(
        id=row.id,
        unit_code=row.unit_code,
        slug=product.slug,
        store_id=row.store_id,
        trade_in_id=row.trade_in_id,
        category=product.category,
        brand_code=product.brand_code,
        name_vi=tr_vi.name,
        name_en=tr_en.name,
        description_vi=tr_vi.description,
        description_en=tr_en.description,
        size=variant.size or variant.options.get("size", ""),
        colour=variant.finish or variant.options.get("finish", ""),
        price_vnd=variant.price_vnd,
        weight_grams=variant.weight_grams,
        lifecycle=product.lifecycle,
        on_hand=on_hand,
        held=held,
        available=available,
        sold=sold,
        condition_grade=grade,
        condition_vi=row.condition_vi,
        condition_en=row.condition_en,
        inspection_checks=InspectionChecks.model_validate(row.inspection_checks),
        frame_serial=row.frame_serial,
        warranty_months=row.warranty_months,
        inspected_at=row.inspected_at,
        revision=row.revision,
        product_revision=product.revision,
        sku_revision=variant.revision,
        photo_count=photo_count,
    )


def fetch_pre_owned(
    db: Session,
    *,
    status: PreOwnedStatus,
    store_id: int | None,
    offset: int,
    listing_id: UUID | None = None,
) -> list[PreOwnedAdminView]:
    tr_vi = aliased(ProductTranslation)
    tr_en = aliased(ProductTranslation)
    stock_totals = (
        select(
            Inventory.variant_id.label("variant_id"),
            func.coalesce(func.sum(Inventory.on_hand), 0).label("on_hand"),
            func.coalesce(func.sum(Inventory.held), 0).label("held"),
        )
        .group_by(Inventory.variant_id)
        .subquery()
    )
    photo_counts = (
        select(
            ProductPhoto.product_id.label("product_id"),
            func.count(ProductPhoto.id).label("photo_count"),
        )
        .where(ProductPhoto.retired.is_(False))
        .group_by(ProductPhoto.product_id)
        .subquery()
    )
    on_hand = func.coalesce(stock_totals.c.on_hand, 0)
    held = func.coalesce(stock_totals.c.held, 0)
    unrestored_sale = has_unrestored_sale(Variant.id)
    photo_count = func.coalesce(photo_counts.c.photo_count, 0)
    query = (
        select(
            PreOwnedBike,
            Product,
            Variant,
            tr_vi,
            tr_en,
            on_hand,
            held,
            unrestored_sale,
            photo_count,
        )
        .join(Product, Product.id == PreOwnedBike.product_id)
        .join(Variant, Variant.id == PreOwnedBike.variant_id)
        .join(tr_vi, (tr_vi.product_id == Product.id) & (tr_vi.locale == "vi"))
        .join(tr_en, (tr_en.product_id == Product.id) & (tr_en.locale == "en"))
        .outerjoin(stock_totals, stock_totals.c.variant_id == Variant.id)
        .outerjoin(photo_counts, photo_counts.c.product_id == Product.id)
    )
    if store_id is not None:
        query = query.where(PreOwnedBike.store_id == store_id)
    if listing_id is not None:
        query = query.where(PreOwnedBike.id == listing_id)
    if status == "available":
        query = query.where(Product.lifecycle == "active", on_hand - held > 0)
    elif status == "sold":
        query = query.where(on_hand == 0, unrestored_sale)
    elif status == "draft":
        query = query.where(Product.lifecycle == "draft")
    elif status == "archived":
        query = query.where(Product.lifecycle == "archived")
    return [
        to_admin_view(
            row,
            product,
            variant,
            vi_row,
            en_row,
            stock_on_hand,
            stock_held,
            sold_order,
            photos,
        )
        for (
            row,
            product,
            variant,
            vi_row,
            en_row,
            stock_on_hand,
            stock_held,
            sold_order,
            photos,
        ) in db.execute(
            query.order_by(PreOwnedBike.inspected_at.desc(), PreOwnedBike.id)
            .offset(offset)
            .limit(50)
        )
    ]


@router.get("")
def list_pre_owned(
    request: Request,
    response: Response,
    db: Database,
    status: PreOwnedStatus = "all",
    offset: Annotated[int, Query(ge=0, le=2_147_483_647)] = 0,
) -> list[PreOwnedAdminView]:
    response.headers["Cache-Control"] = "no-store"
    with db.begin():
        actor = staff_user(request, db)
        return fetch_pre_owned(
            db,
            status=status,
            store_id=None if actor.role == "admin" else actor.store_id,
            offset=offset,
        )


@router.post("", status_code=201, dependencies=mutation)
def create_pre_owned(
    data: PreOwnedCreate,
    request: Request,
    response: Response,
    db: Database,
    key: Annotated[
        str | None, Header(alias="Idempotency-Key", min_length=1, max_length=128)
    ] = None,
) -> PreOwnedAdminView:
    response.headers["Cache-Control"] = "no-store"
    with db.begin():
        actor = staff_user(request, db)
        require_store(actor, data.store_id)
        if actor.role != "admin" and (data.publish or data.price_vnd is not None):
            raise HTTPException(403, detail={"code": "pre_owned_admin_required"})
        digest = None
        if data.trade_in_id is None:
            if key is None:
                raise HTTPException(422, detail={"code": "idempotency_key_required"})
            digest = hashlib.sha256(
                data.model_dump_json(exclude_none=True).encode()
            ).hexdigest()
            previous = db.scalar(
                select(PreOwnedBike).where(
                    PreOwnedBike.inspected_by == actor.id,
                    PreOwnedBike.request_key == key,
                )
            )
            if previous is not None:
                if previous.request_digest != digest:
                    raise conflict("idempotency_conflict")
                require_store(actor, previous.store_id)
                [listing] = fetch_pre_owned(
                    db, status="all", store_id=None, offset=0, listing_id=previous.id
                )
                return listing
        if db.get(Store, data.store_id) is None:
            raise HTTPException(404, detail={"code": "unknown_store"})
        if locked_category(db, data.category).retired:
            raise conflict("category_retired")
        if data.brand_code is not None:
            brand = db.get(Brand, data.brand_code, with_for_update=True)
            if brand is None:
                raise HTTPException(404, detail={"code": "brand_not_found"})
            if brand.retired:
                raise conflict("brand_retired")

        if data.trade_in_id is not None:
            trade_in = db.get(TradeIn, data.trade_in_id, with_for_update=True)
            if trade_in is None:
                raise HTTPException(404, detail={"code": "trade_in_not_found"})
            receipt = old_bike_receipts(db, [trade_in.id]).get(trade_in.id)
            if receipt is None:
                raise conflict("trade_in_not_received")
            _, holding_store = receipt
            require_store(actor, holding_store)
            if data.store_id != holding_store:
                raise conflict("trade_in_wrong_store")
            if (
                db.scalar(
                    select(PreOwnedBike.id).where(
                        PreOwnedBike.trade_in_id == trade_in.id
                    )
                )
                is not None
            ):
                raise conflict("trade_in_already_listed")

        now = database_time(db)
        if data.unit_code is not None:
            unit_code = data.unit_code
            check_code(db, unit_code)
            if (
                db.scalar(
                    select(PreOwnedBike.id)
                    .where(func.lower(PreOwnedBike.unit_code) == unit_code.lower())
                    .limit(1)
                )
                is not None
            ):
                raise conflict("sku_taken")
        else:
            unit_code = generate_unit_code(db, now)

        slug = unique_slug(db, unit_code)
        bike = Bike(
            slug=slug,
            category=data.category,
            published=data.publish,
            demo=False,
        )
        db.add(bike)
        db.flush()

        product = Product(
            slug=slug,
            kind="bike",
            category=data.category,
            brand_code=data.brand_code,
            bike_id=bike.id,
            lifecycle="active" if data.publish else "draft",
            provenance={"pre_owned": True},
        )
        db.add(product)
        db.flush()

        tr_vi = ProductTranslation(
            product_id=product.id,
            locale="vi",
            name=data.name_vi,
            description=data.description_vi,
        )
        tr_en = ProductTranslation(
            product_id=product.id,
            locale="en",
            name=data.name_en,
            description=data.description_en,
        )
        db.add_all((tr_vi, tr_en))
        db.add(ProductFinish(product_id=product.id, name=data.colour))

        variant = Variant(
            product_id=product.id,
            bike_id=bike.id,
            sku=unit_code,
            size=data.size,
            finish=data.colour,
            options={"size": data.size, "finish": data.colour},
            price_vnd=data.price_vnd,
            weight_grams=data.weight_grams,
            archived=False,
        )
        db.add(variant)
        db.flush()

        db.add(
            Inventory(
                store_id=data.store_id,
                variant_id=variant.id,
                lot="resale",
                on_hand=1,
                held=0,
            )
        )
        row = PreOwnedBike(
            product_id=product.id,
            variant_id=variant.id,
            trade_in_id=data.trade_in_id,
            store_id=data.store_id,
            unit_code=unit_code,
            condition_grade=data.condition_grade,
            condition_vi=data.condition_vi,
            condition_en=data.condition_en,
            inspection_checks=data.inspection_checks.model_dump(),
            frame_serial=data.frame_serial,
            warranty_months=data.warranty_months,
            inspected_at=now,
            inspected_by=actor.id,
            request_key=key if digest is not None else None,
            request_digest=digest,
        )
        db.add(row)
        try:
            db.flush()
        except IntegrityError as error:
            constraint = getattr(
                getattr(error.orig, "diag", None), "constraint_name", None
            )
            if constraint == "uq_pre_owned_bikes_trade_in_id":
                raise conflict("trade_in_already_listed") from error
            if constraint in ("uq_variants_sku", "uq_pre_owned_bikes_unit_code"):
                raise conflict("sku_taken") from error
            raise

        if data.publish:
            require_sale_ready(db, product)
        audit_change(
            db,
            actor.id,
            "pre_owned.create",
            subject_id=row.id,
            store_id=row.store_id,
            target={"vi": tr_vi.name, "en": tr_en.name},
            changes=changed(None, pre_owned_facts(row, product, variant, tr_vi, tr_en)),
        )
        return to_admin_view(row, product, variant, tr_vi, tr_en, 1, 0, False, 0)


@router.patch("/{pre_owned_id}", dependencies=mutation)
def update_pre_owned(
    pre_owned_id: UUID,
    data: PreOwnedUpdate,
    request: Request,
    response: Response,
    db: Database,
) -> PreOwnedAdminView:
    response.headers["Cache-Control"] = "no-store"
    with db.begin():
        actor = staff_user(request, db)
        row = db.get(PreOwnedBike, pre_owned_id, with_for_update=True)
        if row is None:
            raise HTTPException(404, detail={"code": "pre_owned_not_found"})
        require_store(actor, row.store_id)
        if row.revision != data.revision:
            raise conflict("pre_owned_changed", revision=row.revision)

        variant = db.get_one(Variant, row.variant_id, with_for_update=True)
        product = db.get_one(Product, row.product_id, with_for_update=True)
        lifecycle_changed = (
            data.lifecycle is not None and data.lifecycle != product.lifecycle
        )
        publishing = lifecycle_changed and data.lifecycle == "active"
        if actor.role != "admin" and (
            data.lifecycle is not None or data.price_vnd is not None
        ):
            raise HTTPException(403, detail={"code": "pre_owned_admin_required"})
        if (
            (
                data.product_revision is not None
                or any(
                    value is not None
                    for value in (
                        data.name_vi,
                        data.name_en,
                        data.description_vi,
                        data.description_en,
                        data.lifecycle,
                    )
                )
            )
            and data.product_revision != product.revision
        ) or (
            (
                data.sku_revision is not None
                or data.price_vnd is not None
                or "weight_grams" in data.model_fields_set
            )
            and data.sku_revision != variant.revision
        ):
            raise conflict("pre_owned_changed", revision=row.revision)
        tr_vi = db.get_one(ProductTranslation, (product.id, "vi"), with_for_update=True)
        tr_en = db.get_one(ProductTranslation, (product.id, "en"), with_for_update=True)

        on_hand = (
            db.scalar(
                select(func.coalesce(func.sum(Inventory.on_hand), 0)).where(
                    Inventory.variant_id == variant.id
                )
            )
            or 0
        )
        held = (
            db.scalar(
                select(func.coalesce(func.sum(Inventory.held), 0)).where(
                    Inventory.variant_id == variant.id
                )
            )
            or 0
        )
        unrestored_sale = bool(db.scalar(select(has_unrestored_sale(variant.id))))

        target = {"vi": tr_vi.name, "en": tr_en.name}
        before = pre_owned_facts(row, product, variant, tr_vi, tr_en)
        old_checks = dict(row.inspection_checks)

        product_changed = False
        variant_changed = False
        if data.name_vi is not None and data.name_vi != tr_vi.name:
            tr_vi.name = data.name_vi
            product_changed = True
        if data.name_en is not None and data.name_en != tr_en.name:
            tr_en.name = data.name_en
            product_changed = True
        if data.description_vi is not None and data.description_vi != tr_vi.description:
            tr_vi.description = data.description_vi
            product_changed = True
        if data.description_en is not None and data.description_en != tr_en.description:
            tr_en.description = data.description_en
            product_changed = True
        if data.lifecycle is not None and data.lifecycle != product.lifecycle:
            product.lifecycle = data.lifecycle
            if product.bike_id is not None:
                db.get_one(Bike, product.bike_id).published = data.lifecycle == "active"
            product_changed = True
        if data.price_vnd is not None and data.price_vnd != variant.price_vnd:
            require_price_confirmation(
                variant.price_vnd, data.price_vnd, data.big_change
            )
            variant.price_vnd = data.price_vnd
            variant_changed = True
        if (
            "weight_grams" in data.model_fields_set
            and data.weight_grams != variant.weight_grams
        ):
            variant.weight_grams = data.weight_grams
            variant_changed = True
        if data.condition_grade is not None:
            row.condition_grade = data.condition_grade
        if data.condition_vi is not None:
            row.condition_vi = data.condition_vi
        if data.condition_en is not None:
            row.condition_en = data.condition_en
        if data.inspection_checks is not None:
            row.inspection_checks = data.inspection_checks.model_dump()
        if "frame_serial" in data.model_fields_set:
            row.frame_serial = data.frame_serial
        if data.warranty_months is not None:
            row.warranty_months = data.warranty_months

        if publishing:
            db.flush()
            require_sale_ready(db, product)
        diff = changed(before, pre_owned_facts(row, product, variant, tr_vi, tr_en))
        if diff or row.inspection_checks != old_checks:
            row.revision += 1
            if product_changed:
                product.revision += 1
            if variant_changed:
                variant.revision += 1
            audit_change(
                db,
                actor.id,
                "pre_owned.update",
                subject_id=row.id,
                store_id=row.store_id,
                target=target,
                changes=diff,
            )

        photo_count = (
            db.scalar(
                select(func.count(ProductPhoto.id)).where(
                    ProductPhoto.product_id == product.id,
                    ProductPhoto.retired.is_(False),
                )
            )
            or 0
        )
        return to_admin_view(
            row,
            product,
            variant,
            tr_vi,
            tr_en,
            on_hand,
            held,
            unrestored_sale,
            photo_count,
        )
