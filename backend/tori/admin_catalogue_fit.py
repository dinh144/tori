"""Admin endpoints for brands, product tags, bike size rules, and 3D part hotspots."""

from collections import defaultdict
from datetime import date, datetime
from decimal import Decimal
from itertools import pairwise
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Path, Response
from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    HttpUrl,
    StringConstraints,
    TypeAdapter,
    ValidationError,
)
from sqlalchemy import ColumnElement, delete, func, or_, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, aliased

from tori.admin import Administrator
from tori.admin_audit import AuditField, Names, audit_change, changed, named
from tori.admin_audit import fields as audit_fields
from tori.admin_audit import product_names as audit_names
from tori.auth import require_origin
from tori.db import Database
from tori.handover import Point
from tori.hardware_fit import Interface
from tori.models import (
    Brand,
    PartHotspot,
    Product,
    ProductMedia,
    ProductTag,
    ProductTagLink,
    ProductTranslation,
    Service,
    SizeRule,
    Variant,
)
from tori.rates import database_time

router = APIRouter()
mutation = [Depends(require_origin)]

Code = Annotated[
    str,
    StringConstraints(
        strip_whitespace=True,
        min_length=1,
        max_length=80,
        pattern=r"^[a-z0-9]+(?:-[a-z0-9]+)*$",
    ),
]
CodePath = Annotated[
    str, Path(min_length=1, max_length=80, pattern=r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
]
SlugPath = Annotated[str, Path(min_length=1, max_length=120)]
IntId = Annotated[int, Path(gt=0, le=2_147_483_647)]
Label = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=180)
]
Revision = Annotated[int, Field(ge=1, le=2_147_483_647)]
Coord = Annotated[float, Field(ge=-10.0, le=10.0, allow_inf_nan=False)]


def no_store_204() -> Response:
    return Response(status_code=204, headers={"Cache-Control": "no-store"})


# ---------------------------------------------------------------------------
# Brands
# ---------------------------------------------------------------------------


class BrandCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    code: Code
    name: Label


class BrandUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: Label
    revision: Revision


class BrandView(BaseModel):
    code: str
    name: str
    retired: bool
    revision: int
    product_count: int


def brand_product_count(db: Session, code: str, name: str) -> int:
    provenance_brand = Product.provenance["brand"].as_string()
    return int(
        db.scalar(
            select(func.count(Product.id)).where(
                or_(
                    Product.brand_code == code,
                    Product.brand_code.is_(None)
                    & (func.lower(func.btrim(provenance_brand)) == name.lower()),
                )
            )
        )
        or 0
    )


def brand_view(db: Session, row: Brand) -> BrandView:
    return BrandView(
        code=row.code,
        name=row.name,
        retired=row.retired,
        revision=row.revision,
        product_count=brand_product_count(db, row.code, row.name),
    )


def locked_brand(db: Session, code: str) -> Brand:
    row = db.get(Brand, code, with_for_update=True)
    if row is None:
        raise HTTPException(404, detail={"code": "brand_not_found"})
    return row


@router.get("/admin/brands")
def list_brands(db: Database, user: Administrator) -> list[BrandView]:
    rows = list(db.scalars(select(Brand).order_by(Brand.retired, Brand.code)))
    return [brand_view(db, row) for row in rows]


@router.post("/admin/brands", status_code=201, dependencies=mutation)
def create_brand(data: BrandCreate, db: Database, user: Administrator) -> BrandView:
    existing_name = db.scalar(
        select(Brand.code).where(func.lower(Brand.name) == data.name.lower())
    )
    if existing_name is not None:
        raise HTTPException(409, detail={"code": "brand_name_exists"})
    try:
        row = db.scalar(
            insert(Brand)
            .values(code=data.code, name=data.name)
            .on_conflict_do_nothing(index_elements=[Brand.code])
            .returning(Brand)
        )
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, detail={"code": "brand_name_exists"}) from None
    if row is None:
        raise HTTPException(409, detail={"code": "brand_exists"})
    audit_change(
        db,
        user.id,
        "brand.create",
        subject_id=row.code,
        target=row.name,
        changes={"name": [row.name]},
    )
    result = brand_view(db, row)
    db.commit()
    return result


@router.patch("/admin/brands/{code}", dependencies=mutation)
def update_brand(
    code: CodePath, data: BrandUpdate, db: Database, user: Administrator
) -> BrandView:
    row = locked_brand(db, code)
    if row.revision != data.revision:
        raise HTTPException(
            409, detail={"code": "brand_changed", "revision": row.revision}
        )
    clash = db.scalar(
        select(Brand.code).where(
            Brand.code != code, func.lower(Brand.name) == data.name.lower()
        )
    )
    if clash is not None:
        raise HTTPException(409, detail={"code": "brand_name_exists"})
    before = row.name
    row.name = data.name
    row.revision += 1
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, detail={"code": "brand_name_exists"}) from None
    audit_change(
        db,
        user.id,
        "brand.update",
        subject_id=row.code,
        target=before,
        changes=changed({"name": before}, {"name": row.name}),
    )
    result = brand_view(db, row)
    db.commit()
    return result


@router.post("/admin/brands/{code}/retire", dependencies=mutation)
def retire_brand(code: CodePath, db: Database, user: Administrator) -> BrandView:
    row = locked_brand(db, code)
    was = row.retired
    row.retired = True
    row.revision += 1
    audit_change(
        db,
        user.id,
        "brand.retire",
        subject_id=row.code,
        target=row.name,
        changes=changed({"retired": was}, {"retired": True}),
    )
    result = brand_view(db, row)
    db.commit()
    return result


@router.post("/admin/brands/{code}/reactivate", dependencies=mutation)
def reactivate_brand(code: CodePath, db: Database, user: Administrator) -> BrandView:
    row = locked_brand(db, code)
    was = row.retired
    row.retired = False
    row.revision += 1
    audit_change(
        db,
        user.id,
        "brand.reactivate",
        subject_id=row.code,
        target=row.name,
        changes=changed({"retired": was}, {"retired": False}),
    )
    result = brand_view(db, row)
    db.commit()
    return result


@router.delete("/admin/brands/{code}", status_code=204, dependencies=mutation)
def delete_brand(code: CodePath, db: Database, user: Administrator) -> Response:
    row = locked_brand(db, code)
    count = brand_product_count(db, row.code, row.name)
    if count > 0:
        raise HTTPException(
            409, detail={"code": "brand_in_use", "product_count": count}
        )
    db.delete(row)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            409, detail={"code": "brand_in_use", "product_count": 1}
        ) from None
    audit_change(
        db,
        user.id,
        "brand.delete",
        subject_id=code,
        target=row.name,
        changes={"name": [row.name]},
    )
    db.commit()
    return no_store_204()


# ---------------------------------------------------------------------------
# Product tags
# ---------------------------------------------------------------------------


class TagCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    code: Code
    name_vi: Label
    name_en: Label


class TagUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name_vi: Label
    name_en: Label
    revision: Revision


class TagView(BaseModel):
    code: str
    name_vi: str
    name_en: str
    retired: bool
    revision: int
    product_count: int


def tag_product_count(db: Session, code: str) -> int:
    return int(
        db.scalar(
            select(func.count(ProductTagLink.product_id)).where(
                ProductTagLink.tag_code == code
            )
        )
        or 0
    )


def tag_view(db: Session, row: ProductTag) -> TagView:
    return TagView(
        code=row.code,
        name_vi=row.name_vi,
        name_en=row.name_en,
        retired=row.retired,
        revision=row.revision,
        product_count=tag_product_count(db, row.code),
    )


def locked_tag(db: Session, code: str) -> ProductTag:
    row = db.get(ProductTag, code, with_for_update=True)
    if row is None:
        raise HTTPException(404, detail={"code": "tag_not_found"})
    return row


@router.get("/admin/tags")
def list_tags(db: Database, user: Administrator) -> list[TagView]:
    rows = list(
        db.scalars(select(ProductTag).order_by(ProductTag.retired, ProductTag.code))
    )
    counts = {
        code: int(count)
        for code, count in db.execute(
            select(ProductTagLink.tag_code, func.count(ProductTagLink.product_id))
            .group_by(ProductTagLink.tag_code)
            .order_by(ProductTagLink.tag_code)
        )
    }
    return [
        TagView(
            code=row.code,
            name_vi=row.name_vi,
            name_en=row.name_en,
            retired=row.retired,
            revision=row.revision,
            product_count=int(counts.get(row.code, 0)),
        )
        for row in rows
    ]


@router.post("/admin/tags", status_code=201, dependencies=mutation)
def create_tag(data: TagCreate, db: Database, user: Administrator) -> TagView:
    row = db.scalar(
        insert(ProductTag)
        .values(code=data.code, name_vi=data.name_vi, name_en=data.name_en)
        .on_conflict_do_nothing(index_elements=[ProductTag.code])
        .returning(ProductTag)
    )
    if row is None:
        raise HTTPException(409, detail={"code": "tag_exists"})
    audit_change(
        db,
        user.id,
        "tag.create",
        subject_id=row.code,
        target=named(row),
        changes=changed(None, audit_fields(row, "name_vi", "name_en")),
    )
    result = tag_view(db, row)
    db.commit()
    return result


@router.patch("/admin/tags/{code}", dependencies=mutation)
def update_tag(
    code: CodePath, data: TagUpdate, db: Database, user: Administrator
) -> TagView:
    row = locked_tag(db, code)
    if row.revision != data.revision:
        raise HTTPException(
            409, detail={"code": "tag_changed", "revision": row.revision}
        )
    target, before = named(row), audit_fields(row, "name_vi", "name_en")
    row.name_vi = data.name_vi
    row.name_en = data.name_en
    row.revision += 1
    audit_change(
        db,
        user.id,
        "tag.update",
        subject_id=row.code,
        target=target,
        changes=changed(before, audit_fields(row, "name_vi", "name_en")),
    )
    result = tag_view(db, row)
    db.commit()
    return result


@router.post("/admin/tags/{code}/retire", dependencies=mutation)
def retire_tag(code: CodePath, db: Database, user: Administrator) -> TagView:
    row = locked_tag(db, code)
    was = row.retired
    row.retired = True
    row.revision += 1
    audit_change(
        db,
        user.id,
        "tag.retire",
        subject_id=row.code,
        target=named(row),
        changes=changed({"retired": was}, {"retired": True}),
    )
    result = tag_view(db, row)
    db.commit()
    return result


@router.post("/admin/tags/{code}/reactivate", dependencies=mutation)
def reactivate_tag(code: CodePath, db: Database, user: Administrator) -> TagView:
    row = locked_tag(db, code)
    was = row.retired
    row.retired = False
    row.revision += 1
    audit_change(
        db,
        user.id,
        "tag.reactivate",
        subject_id=row.code,
        target=named(row),
        changes=changed({"retired": was}, {"retired": False}),
    )
    result = tag_view(db, row)
    db.commit()
    return result


@router.delete("/admin/tags/{code}", status_code=204, dependencies=mutation)
def delete_tag(code: CodePath, db: Database, user: Administrator) -> Response:
    row = locked_tag(db, code)
    count = tag_product_count(db, row.code)
    if count > 0:
        raise HTTPException(409, detail={"code": "tag_in_use", "product_count": count})
    db.delete(row)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            409, detail={"code": "tag_in_use", "product_count": 1}
        ) from None
    audit_change(
        db,
        user.id,
        "tag.delete",
        subject_id=code,
        target=named(row),
        changes=changed(None, audit_fields(row, "name_vi", "name_en")),
    )
    db.commit()
    return no_store_204()


# ---------------------------------------------------------------------------
# Bike helpers
# ---------------------------------------------------------------------------


def find_bike_product(
    db: Session, slug: str, *, lock: bool = False, active_only: bool = False
) -> Product:
    query = select(Product).where(Product.slug == slug)
    if active_only:
        query = query.where(Product.lifecycle == "active", Product.kind == "bike")
    product = db.scalar(query.with_for_update() if lock else query)
    if product is None:
        raise HTTPException(404, detail={"code": "bike_not_found"})
    if product.kind != "bike":
        raise HTTPException(422, detail={"code": "bike_product_required"})
    return product


def product_names(db: Session, product_id: int, fallback: str) -> tuple[str, str]:
    translations = {
        row.locale: row.name
        for row in db.scalars(
            select(ProductTranslation).where(
                ProductTranslation.product_id == product_id
            )
        )
    }
    return translations.get("vi", fallback), translations.get("en", fallback)


def variant_sizes(db: Session, of: ColumnElement[bool]) -> dict[int, list[str]]:
    """The sizes on sale of each of these products, in order."""
    size = func.nullif(
        func.btrim(func.coalesce(Variant.size, Variant.options["size"].astext, "")),
        "",
    )
    sizes = defaultdict[int, list[str]](list)
    for product_id, name in db.execute(
        select(Variant.product_id, size)
        .join(Product, Product.id == Variant.product_id)
        .where(of, Variant.archived.is_(False), size.is_not(None))
        .distinct()
        .order_by(Variant.product_id, size)
    ):
        sizes[product_id].append(name)
    return sizes


def bike_variant_sizes(db: Session, product_id: int) -> list[str]:
    return variant_sizes(db, Product.id == product_id).get(product_id, [])


# ---------------------------------------------------------------------------
# Size rules per bike
# ---------------------------------------------------------------------------

source_url_adapter = TypeAdapter(HttpUrl)


class SizeRuleInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    size: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=40)
    ]
    min_cm: Annotated[float, Field(ge=50, le=250, allow_inf_nan=False)]
    max_cm: Annotated[float, Field(ge=50, le=250, allow_inf_nan=False)]
    source_url: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)
    ]
    chart_version: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)
    ]
    region: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=40)
    ]
    model_year: Annotated[int, Field(ge=1990, le=2100)]
    verified_on: date


class SizeRuleItem(SizeRuleInput):
    pass


class SizeRulesReplace(BaseModel):
    model_config = ConfigDict(extra="forbid")
    rules: list[SizeRuleInput] = Field(max_length=25)


class BikeSizeSummary(BaseModel):
    slug: str
    name_vi: str
    name_en: str
    category: str
    lifecycle: str
    variant_sizes: list[str]
    rule_count: int


class BikeSizeRulesView(BaseModel):
    slug: str
    name_vi: str
    name_en: str
    variant_sizes: list[str]
    rules: list[SizeRuleItem]


def validate_size_rules(
    rules: list[SizeRuleInput], allowed_sizes: list[str]
) -> list[SizeRuleInput]:
    canonical_sizes = {size.lower(): size for size in allowed_sizes}
    seen: set[str] = set()
    normalized: list[SizeRuleInput] = []
    for rule in rules:
        try:
            source_url_adapter.validate_python(rule.source_url)
        except ValidationError:
            raise HTTPException(
                422, detail={"code": "invalid_source_url", "size": rule.size}
            ) from None
        if Decimal(str(rule.min_cm)) >= Decimal(str(rule.max_cm)):
            raise HTTPException(
                422, detail={"code": "invalid_size_bounds", "size": rule.size}
            )
        canonical = canonical_sizes.get(rule.size.lower())
        if canonical is None:
            raise HTTPException(
                422,
                detail={
                    "code": "unknown_bike_size",
                    "size": rule.size,
                    "allowed_sizes": allowed_sizes,
                },
            )
        key = canonical.lower()
        if key in seen:
            raise HTTPException(
                422, detail={"code": "duplicate_size", "size": canonical}
            )
        seen.add(key)
        normalized.append(rule.model_copy(update={"size": canonical}))

    ordered = sorted(
        normalized,
        key=lambda item: (
            Decimal(str(item.min_cm)),
            Decimal(str(item.max_cm)),
            item.size,
        ),
    )
    for prev, curr in pairwise(ordered):
        prev_max = Decimal(str(prev.max_cm))
        curr_min = Decimal(str(curr.min_cm))
        if curr_min < prev_max:
            raise HTTPException(
                422,
                detail={
                    "code": "size_range_overlap",
                    "first_size": prev.size,
                    "second_size": curr.size,
                    "overlap_from_cm": curr.min_cm,
                    "overlap_to_cm": min(prev.max_cm, curr.max_cm),
                },
            )
        if curr_min > prev_max:
            raise HTTPException(
                422,
                detail={
                    "code": "size_range_gap",
                    "first_size": prev.size,
                    "second_size": curr.size,
                    "gap_from_cm": prev.max_cm,
                    "gap_to_cm": curr.min_cm,
                },
            )
    return ordered


def load_size_rules(db: Session, product_id: int) -> list[SizeRuleItem]:
    rows = list(db.scalars(select(SizeRule).where(SizeRule.product_id == product_id)))
    items = [
        SizeRuleItem(
            size=row.size,
            min_cm=float(row.bounds["min_cm"]),
            max_cm=float(row.bounds["max_cm"]),
            source_url=row.source_url,
            chart_version=row.chart_version,
            region=row.region,
            model_year=row.model_year,
            verified_on=row.verified_on,
        )
        for row in rows
    ]
    return sorted(items, key=lambda item: (item.min_cm, item.max_cm, item.size))


def size_rule_facts(db: Session, product_id: int) -> dict[AuditField, Any]:
    rules = load_size_rules(db, product_id)
    charts = [
        f"{rule.chart_version}, {rule.region} {rule.model_year}, "
        f"{rule.verified_on}, {rule.source_url}"
        for rule in rules
    ]
    if len(set(charts)) > 1:
        charts = [f"{rule.size}: {chart}" for rule, chart in zip(rules, charts)]
    return {
        "sizes": [f"{rule.size}: {rule.min_cm:g}–{rule.max_cm:g} cm" for rule in rules]
        or None,
        "chart": list(dict.fromkeys(charts)) or None,
    }


@router.get("/admin/size-rules")
def list_bike_size_summaries(
    db: Database, user: Administrator
) -> list[BikeSizeSummary]:
    vi, en = aliased(ProductTranslation), aliased(ProductTranslation)
    is_bike = Product.kind == "bike"
    rule_counts = {
        pid: int(count)
        for pid, count in db.execute(
            select(SizeRule.product_id, func.count(SizeRule.size)).group_by(
                SizeRule.product_id
            )
        )
    }
    sizes = variant_sizes(db, is_bike)
    return [
        BikeSizeSummary(
            slug=slug,
            name_vi=name_vi or slug,
            name_en=name_en or slug,
            category=category,
            lifecycle=lifecycle,
            variant_sizes=sizes.get(product_id, []),
            rule_count=rule_counts.get(product_id, 0),
        )
        for product_id, slug, category, lifecycle, name_vi, name_en in db.execute(
            select(
                Product.id,
                Product.slug,
                Product.category,
                Product.lifecycle,
                vi.name,
                en.name,
            )
            .outerjoin(vi, (vi.product_id == Product.id) & (vi.locale == "vi"))
            .outerjoin(en, (en.product_id == Product.id) & (en.locale == "en"))
            .where(is_bike)
            .order_by(Product.slug)
        )
    ]


@router.get("/admin/bikes/{slug}/size-rules")
def get_bike_size_rules(
    slug: SlugPath, db: Database, user: Administrator
) -> BikeSizeRulesView:
    bike = find_bike_product(db, slug)
    name_vi, name_en = product_names(db, bike.id, bike.slug)
    return BikeSizeRulesView(
        slug=bike.slug,
        name_vi=name_vi,
        name_en=name_en,
        variant_sizes=bike_variant_sizes(db, bike.id),
        rules=load_size_rules(db, bike.id),
    )


@router.put("/admin/bikes/{slug}/size-rules", dependencies=mutation)
def replace_bike_size_rules(
    slug: SlugPath, data: SizeRulesReplace, db: Database, user: Administrator
) -> BikeSizeRulesView:
    bike = find_bike_product(db, slug, lock=True)
    allowed_sizes = bike_variant_sizes(db, bike.id)
    ordered = validate_size_rules(data.rules, allowed_sizes)
    before = size_rule_facts(db, bike.id)
    db.execute(delete(SizeRule).where(SizeRule.product_id == bike.id))
    db.flush()
    for rule in ordered:
        db.add(
            SizeRule(
                product_id=bike.id,
                size=rule.size,
                source_url=rule.source_url,
                chart_version=rule.chart_version,
                region=rule.region,
                model_year=rule.model_year,
                verified_on=rule.verified_on,
                bounds={"min_cm": rule.min_cm, "max_cm": rule.max_cm},
            )
        )
    db.flush()
    audit_change(
        db,
        user.id,
        "size_rule.save",
        subject_id=bike.slug,
        target=audit_names(db, bike.id),
        changes=changed(before, size_rule_facts(db, bike.id)),
    )
    name_vi, name_en = product_names(db, bike.id, bike.slug)
    view = BikeSizeRulesView(
        slug=bike.slug,
        name_vi=name_vi,
        name_en=name_en,
        variant_sizes=allowed_sizes,
        rules=load_size_rules(db, bike.id),
    )
    db.commit()
    return view


@router.get("/bikes/{slug}/size-rules")
def public_bike_size_rules(slug: SlugPath, db: Database) -> list[SizeRuleItem]:
    bike = find_bike_product(db, slug, active_only=True)
    return load_size_rules(db, bike.id)


# ---------------------------------------------------------------------------
# 3D bike part hotspots
# ---------------------------------------------------------------------------


class HotspotVariantOption(BaseModel):
    id: int
    sku: str
    size: str | None
    finish: str | None
    revision: int
    archived: bool


class HotspotMediaOption(BaseModel):
    id: int
    version: str
    finish_name: str | None
    glb_path: str | None
    poster_path: str
    photo_reviewed: bool
    model_reviewed: bool


class PartOption(BaseModel):
    sku: str
    product_slug: str
    name_vi: str
    name_en: str
    category: str


class ServiceOption(BaseModel):
    code: str
    name_vi: str
    name_en: str
    active: bool


class HotspotView(BaseModel):
    id: int
    variant_id: int
    variant_sku: str
    variant_size: str | None
    variant_finish: str | None
    variant_revision: int
    revision: int
    media_id: int
    glb_path: str | None
    reviewed: bool
    reviewed_at: datetime | None
    vi: str
    en: str
    interface: Interface
    position: tuple[float, float, float] | None
    dimension: str | None
    skus: list[str]
    services: list[str]


class BikeHotspotsView(BaseModel):
    slug: str
    name_vi: str
    name_en: str
    variants: list[HotspotVariantOption]
    media: list[HotspotMediaOption]
    hotspots: list[HotspotView]
    part_options: list[PartOption]
    service_options: list[ServiceOption]


class HotspotCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    variant_id: Annotated[int, Field(gt=0, le=2_147_483_647)]
    media_id: Annotated[int, Field(gt=0, le=2_147_483_647)] | None = None
    vi: Label
    en: Label
    interface: Interface
    position: tuple[Coord, Coord, Coord] | None = None
    dimension: (
        Annotated[
            str, StringConstraints(strip_whitespace=True, min_length=1, max_length=180)
        ]
        | None
    ) = None
    skus: list[
        Annotated[
            str, StringConstraints(strip_whitespace=True, min_length=1, max_length=128)
        ]
    ] = Field(default_factory=list, max_length=50)
    services: list[
        Annotated[
            str, StringConstraints(strip_whitespace=True, min_length=1, max_length=64)
        ]
    ] = Field(default_factory=list, max_length=20)
    reviewed: bool = True


class HotspotUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    variant_id: Annotated[int, Field(gt=0, le=2_147_483_647)] | None = None
    media_id: Annotated[int, Field(gt=0, le=2_147_483_647)] | None = None
    vi: Label
    en: Label
    interface: Interface
    position: tuple[Coord, Coord, Coord] | None = None
    dimension: (
        Annotated[
            str, StringConstraints(strip_whitespace=True, min_length=1, max_length=180)
        ]
        | None
    ) = None
    skus: list[
        Annotated[
            str, StringConstraints(strip_whitespace=True, min_length=1, max_length=128)
        ]
    ] = Field(default_factory=list, max_length=50)
    services: list[
        Annotated[
            str, StringConstraints(strip_whitespace=True, min_length=1, max_length=64)
        ]
    ] = Field(default_factory=list, max_length=20)
    reviewed: bool = True
    sync_revision: bool = True


def resolve_bike_variant(db: Session, bike: Product, variant_id: int) -> Variant:
    variant = db.get(Variant, variant_id)
    if variant is None or variant.product_id != bike.id or variant.bike_id is None:
        raise HTTPException(422, detail={"code": "invalid_bike_variant"})
    return variant


def resolve_hotspot_media(
    db: Session,
    bike: Product,
    variant: Variant,
    media_id: int | None,
) -> ProductMedia:
    if media_id is not None:
        media = db.get(ProductMedia, media_id)
        if (
            media is None
            or media.product_id != bike.id
            or (
                media.finish_name is not None
                and media.finish_name != variant.finish_name
            )
        ):
            raise HTTPException(422, detail={"code": "invalid_product_media"})
        return media
    existing = db.scalar(
        select(ProductMedia)
        .where(
            ProductMedia.product_id == bike.id,
            or_(
                ProductMedia.finish_name == variant.finish_name,
                ProductMedia.finish_name.is_(None),
            ),
        )
        .order_by(
            ProductMedia.photo_reviewed_at.is_not(None).desc(),
            ProductMedia.finish_name.is_not(None).desc(),
            ProductMedia.id.desc(),
        )
        .limit(1)
    )
    if existing is None:
        raise HTTPException(422, detail={"code": "product_media_required"})
    return existing


def validate_hotspot_details(
    db: Session, data: HotspotCreate | HotspotUpdate
) -> dict[str, Any]:
    skus = list(dict.fromkeys(data.skus))
    if skus:
        found_skus = set(
            db.scalars(
                select(Variant.sku).where(
                    Variant.sku.in_(skus), Variant.bike_id.is_(None)
                )
            )
        )
        missing_skus = sorted(set(skus) - found_skus)
        if missing_skus:
            raise HTTPException(
                422, detail={"code": "unknown_part_sku", "skus": missing_skus}
            )
    services = list(dict.fromkeys(data.services))
    if services:
        found_services = set(
            db.scalars(select(Service.code).where(Service.code.in_(services)))
        )
        missing_services = sorted(set(services) - found_services)
        if missing_services:
            raise HTTPException(
                422,
                detail={"code": "unknown_service_code", "codes": missing_services},
            )
    point = Point.model_validate(
        {
            "vi": data.vi,
            "en": data.en,
            "interface": data.interface,
            "position": data.position,
            "dimension": data.dimension,
            "skus": skus,
            "services": services,
        }
    )
    return point.model_dump(mode="json")


def hotspot_view(
    row: PartHotspot, variant: Variant, media: ProductMedia
) -> HotspotView:
    point = Point.model_validate(row.details)
    return HotspotView(
        id=row.id,
        variant_id=row.variant_id,
        variant_sku=variant.sku,
        variant_size=variant.size,
        variant_finish=variant.finish,
        variant_revision=variant.revision,
        revision=row.revision,
        media_id=row.media_id,
        glb_path=media.glb_path,
        reviewed=row.reviewed_at is not None,
        reviewed_at=row.reviewed_at,
        vi=point.vi,
        en=point.en,
        interface=point.interface,
        position=point.position,
        dimension=point.dimension,
        skus=point.skus,
        services=point.services,
    )


@router.get("/admin/bikes/{slug}/hotspots")
def list_bike_hotspots(
    slug: SlugPath, db: Database, user: Administrator
) -> BikeHotspotsView:
    bike = find_bike_product(db, slug)
    name_vi, name_en = product_names(db, bike.id, bike.slug)
    variants = list(
        db.scalars(
            select(Variant)
            .where(Variant.product_id == bike.id, Variant.bike_id.is_not(None))
            .order_by(Variant.archived, Variant.sku)
        )
    )
    media_rows = list(
        db.scalars(
            select(ProductMedia)
            .where(ProductMedia.product_id == bike.id)
            .order_by(ProductMedia.id)
        )
    )
    hotspot_rows = list(
        db.execute(
            select(PartHotspot, Variant, ProductMedia)
            .join(Variant, Variant.id == PartHotspot.variant_id)
            .join(ProductMedia, ProductMedia.id == PartHotspot.media_id)
            .where(Variant.product_id == bike.id)
            .order_by(PartHotspot.id)
        )
    )
    part_rows = list(
        db.execute(
            select(Variant, Product)
            .join(Product, Product.id == Variant.product_id)
            .where(Variant.bike_id.is_(None), Variant.archived.is_(False))
            .order_by(Variant.sku)
        )
    )
    part_ids = {product.id for _, product in part_rows}
    translations: dict[tuple[int, str], str] = {}
    if part_ids:
        for row in db.scalars(
            select(ProductTranslation).where(
                ProductTranslation.product_id.in_(part_ids)
            )
        ):
            translations[(row.product_id, row.locale)] = row.name
    service_rows = list(db.scalars(select(Service).order_by(Service.code)))
    return BikeHotspotsView(
        slug=bike.slug,
        name_vi=name_vi,
        name_en=name_en,
        variants=[
            HotspotVariantOption(
                id=v.id,
                sku=v.sku,
                size=v.size,
                finish=v.finish,
                revision=v.revision,
                archived=v.archived,
            )
            for v in variants
        ],
        media=[
            HotspotMediaOption(
                id=m.id,
                version=m.version,
                finish_name=m.finish_name,
                glb_path=m.glb_path,
                poster_path=m.poster_path,
                photo_reviewed=m.photo_reviewed_at is not None,
                model_reviewed=m.reviewed_at is not None,
            )
            for m in media_rows
        ],
        hotspots=[
            hotspot_view(spot, variant, media) for spot, variant, media in hotspot_rows
        ],
        part_options=[
            PartOption(
                sku=variant.sku,
                product_slug=product.slug,
                name_vi=translations.get((product.id, "vi"), product.slug),
                name_en=translations.get((product.id, "en"), product.slug),
                category=product.category,
            )
            for variant, product in part_rows
        ],
        service_options=[
            ServiceOption(
                code=service.code,
                name_vi=service.name_vi,
                name_en=service.name_en,
                active=service.active,
            )
            for service in service_rows
        ],
    )


def hotspot_facts(db: Session, row: PartHotspot) -> dict[AuditField, Any]:
    details = row.details
    media = db.get_one(ProductMedia, row.media_id)
    return {
        "name_vi": details["vi"],
        "name_en": details["en"],
        "variant": db.get_one(Variant, row.variant_id).sku,
        "version": row.revision,
        "model": f"{media.glb_path or media.poster_path} ({media.version})",
        "interface": details["interface"],
        "position": details.get("position"),
        "dimension": details.get("dimension"),
        "skus": details["skus"] or None,
        "services": details["services"] or None,
        "reviewed": row.reviewed_at is not None,
    }


def hotspot_target(db: Session, bike: Product, row: PartHotspot) -> Names:
    return {
        locale: f"{name} ({row.details[locale]})"
        for locale, name in audit_names(db, bike.id).items()
    }


@router.post("/admin/bikes/{slug}/hotspots", status_code=201, dependencies=mutation)
def create_bike_hotspot(
    slug: SlugPath, data: HotspotCreate, db: Database, user: Administrator
) -> HotspotView:
    bike = find_bike_product(db, slug)
    variant = resolve_bike_variant(db, bike, data.variant_id)
    media = resolve_hotspot_media(db, bike, variant, data.media_id)
    details = validate_hotspot_details(db, data)
    now = database_time(db)
    row = PartHotspot(
        variant_id=variant.id,
        revision=variant.revision,
        media_id=media.id,
        reviewed_at=now if data.reviewed else None,
        details=details,
    )
    db.add(row)
    db.flush()
    audit_change(
        db,
        user.id,
        "hotspot.create",
        subject_id=row.id,
        target=hotspot_target(db, bike, row),
        changes=changed(None, hotspot_facts(db, row)),
    )
    view = hotspot_view(row, variant, media)
    db.commit()
    return view


def locked_bike_hotspot(db: Session, bike: Product, hotspot_id: int) -> PartHotspot:
    row = db.scalar(
        select(PartHotspot)
        .join(Variant, Variant.id == PartHotspot.variant_id)
        .where(PartHotspot.id == hotspot_id, Variant.product_id == bike.id)
        .with_for_update(of=PartHotspot)
    )
    if row is None:
        raise HTTPException(404, detail={"code": "hotspot_not_found"})
    return row


@router.patch("/admin/bikes/{slug}/hotspots/{hotspot_id}", dependencies=mutation)
def update_bike_hotspot(
    slug: SlugPath,
    hotspot_id: IntId,
    data: HotspotUpdate,
    db: Database,
    user: Administrator,
) -> HotspotView:
    bike = find_bike_product(db, slug)
    row = locked_bike_hotspot(db, bike, hotspot_id)
    variant_id = data.variant_id if data.variant_id is not None else row.variant_id
    variant = resolve_bike_variant(db, bike, variant_id)
    media_id = (
        data.media_id
        if data.media_id is not None
        else (row.media_id if variant_id == row.variant_id else None)
    )
    media = resolve_hotspot_media(db, bike, variant, media_id)
    details = validate_hotspot_details(db, data)
    target, before = hotspot_target(db, bike, row), hotspot_facts(db, row)
    row.variant_id = variant.id
    row.media_id = media.id
    if data.sync_revision:
        row.revision = variant.revision
    row.details = details
    if data.reviewed and row.reviewed_at is None:
        row.reviewed_at = database_time(db)
    elif not data.reviewed:
        row.reviewed_at = None
    db.flush()
    audit_change(
        db,
        user.id,
        "hotspot.update",
        subject_id=row.id,
        target=target,
        changes=changed(before, hotspot_facts(db, row)),
    )
    view = hotspot_view(row, variant, media)
    db.commit()
    return view


@router.delete(
    "/admin/bikes/{slug}/hotspots/{hotspot_id}",
    status_code=204,
    dependencies=mutation,
)
def delete_bike_hotspot(
    slug: SlugPath, hotspot_id: IntId, db: Database, user: Administrator
) -> Response:
    bike = find_bike_product(db, slug)
    row = locked_bike_hotspot(db, bike, hotspot_id)
    target, facts = hotspot_target(db, bike, row), hotspot_facts(db, row)
    db.delete(row)
    db.flush()
    audit_change(
        db,
        user.id,
        "hotspot.delete",
        subject_id=hotspot_id,
        target=target,
        changes=changed(None, facts),
    )
    db.commit()
    return no_store_204()
