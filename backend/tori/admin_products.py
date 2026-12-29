"""Administrators add products and keep their SKUs and prices. Nothing is deleted here:
orders, returns and stock keep pointing at the rows, so a SKU is archived instead."""

from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Path
from pydantic import BaseModel, ConfigDict, Field, StringConstraints
from sqlalchemy import func, or_, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from tori.accents import fold
from tori.admin import (
    Administrator,
    Copy,
    ListCode,
    Locale,
    Missing,
    Product,
    locked_category,
    missing_for_sale,
    product_facts,
    product_view,
    set_brand,
    set_tags,
)
from tori.admin_audit import AuditField, audit_change, changed, product_names
from tori.auth import require_origin
from tori.catalogue import Kind
from tori.checkout import conflict
from tori.db import Database
from tori.models import (
    Bike,
    Inventory,
    OrderLine,
    PreOwnedBike,
    PriceDecision,
    ProductFinish,
    ProductTranslation,
    ReturnClaim,
    Store,
    Variant,
)
from tori.models import Product as CatalogueProduct

router = APIRouter(prefix="/admin")
mutation = [Depends(require_origin)]
Code = Annotated[
    str,
    StringConstraints(
        strip_whitespace=True,
        to_upper=True,
        min_length=2,
        max_length=64,
        pattern=r"^[A-Za-z0-9]+(?:[._-][A-Za-z0-9]+)*$",
    ),
]
Option = Annotated[
    str, StringConstraints(strip_whitespace=True, max_length=60, pattern=r"^[^\x00]*$")
]
Price = Annotated[int, Field(strict=True, ge=1_000, le=1_000_000_000)]
Grams = Annotated[int, Field(strict=True, ge=1, le=300_000)]


class ProductCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    slug: str = Field(
        min_length=1, max_length=100, pattern=r"^[a-z0-9]+(?:-[a-z0-9]+)*$"
    )
    kind: Kind
    category: str = Field(min_length=1, max_length=80)
    brand_code: ListCode | None = None
    tags: list[ListCode] = Field(default=[], max_length=30)
    vi: Copy
    en: Copy


class SkuCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    # Of the product: it was edited or archived meanwhile when it differs.
    revision: int = Field(ge=1)
    sku: Code
    size: Option = ""
    colour: Option = ""
    price_vnd: Price | None = None
    weight_grams: Grams | None = None


class SkuUpdate(BaseModel):
    """What is left out stays as it is."""

    model_config = ConfigDict(extra="forbid")

    # Of the SKU itself.
    revision: int = Field(ge=1)
    sku: Code | None = None
    size: Option | None = None
    colour: Option | None = None
    price_vnd: Price | None = None
    weight_grams: Grams | None = None
    archived: bool | None = None
    # The administrator was asked about a change of more than half the price.
    big_change: bool = False


class SkuView(BaseModel):
    id: int
    sku: str
    size: str
    colour: str
    price_vnd: int | None
    weight_grams: int | None
    archived: bool
    revision: int
    # Why the code, size and colour can no longer change.
    fixed: Literal["sold", "imported", "pre_owned"] | None


class Skus(BaseModel):
    skus: list[SkuView]
    missing: list[Missing]


def locked_product(db: Session, slug: str) -> CatalogueProduct:
    product = db.scalar(
        select(CatalogueProduct).where(CatalogueProduct.slug == slug).with_for_update()
    )
    if product is None:
        raise HTTPException(404, "Product not found")
    return product


def sku_list(db: Session, product: CatalogueProduct) -> Skus:
    sold = or_(
        select(OrderLine.id).where(OrderLine.variant_id == Variant.id).exists(),
        select(ReturnClaim.id)
        .where(ReturnClaim.exchange_variant_id == Variant.id)
        .exists(),
    )
    # The importer checks its weight records against these codes and options.
    imported = "id" in product.provenance
    pre_owned = product.provenance.get("pre_owned")
    return Skus(
        skus=[
            SkuView(
                id=row.id,
                sku=row.sku,
                size=row.options.get("size", ""),
                colour=row.options.get("finish", ""),
                price_vnd=row.price_vnd,
                weight_grams=row.weight_grams,
                archived=row.archived,
                revision=row.revision,
                fixed="pre_owned"
                if pre_owned
                else "sold"
                if was_sold
                else "imported"
                if imported
                else None,
            )
            for row, was_sold in db.execute(
                select(Variant, sold)
                .where(Variant.product_id == product.id)
                .order_by(Variant.archived, Variant.sku)
            )
        ],
        missing=missing_for_sale(db, product),
    )


def sku_facts(row: Variant) -> dict[AuditField, Any]:
    return {
        "sku": row.sku,
        "size": row.options.get("size"),
        "colour": row.options.get("finish"),
        "price_vnd": row.price_vnd,
        "weight_grams": row.weight_grams,
        "archived": row.archived,
    }


def read_alike(options: dict[str, str]) -> list[str]:
    return ["".join(fold(options.get(key, "")).split()) for key in ("size", "finish")]


def set_options(
    db: Session, product: CatalogueProduct, row: Variant, size: str, colour: str
) -> None:
    """The caller has the product lock, so no other version comes in between."""
    wanted = read_alike({"size": size, "finish": colour})
    # Two versions that already read alike may still get another code.
    if row.options is None or read_alike(row.options) != wanted:
        others = select(Variant.options).where(Variant.product_id == product.id)
        with db.no_autoflush:
            if any(read_alike(options) == wanted for options in db.scalars(others)):
                raise conflict("options_taken")
    bike = product.bike_id is not None
    if colour or bike:
        db.execute(
            insert(ProductFinish)
            .values(product_id=product.id, name=colour)
            .on_conflict_do_nothing()
        )
    row.size, row.finish = (size, colour) if bike else (None, None)
    row.options = {
        name: value
        for name, value in (("size", size), ("finish", colour))
        if value or bike
    }


def check_code(db: Session, sku: str, variant_id: int | None = None) -> None:
    """The till looks for one code among the SKUs and the bar codes."""
    if db.scalar(
        select(Variant.id)
        .where(
            Variant.id.is_distinct_from(variant_id),
            or_(
                func.lower(Variant.sku) == sku.lower(),
                func.lower(Variant.barcode) == sku.lower(),
            ),
        )
        .limit(1)
    ):
        raise conflict("sku_taken")


def rename_in_decisions(db: Session, product_id: int, old: str, new: str) -> None:
    """Else the new code would forget its regular price and be reduced past the limit."""
    for decision in db.scalars(
        select(PriceDecision).where(
            PriceDecision.product_id == product_id, PriceDecision.prices.has_key(old)
        )
    ):
        decision.prices = {
            new if sku == old else sku: price for sku, price in decision.prices.items()
        }


def flush_sku(db: Session) -> None:
    """New codes are upper case, so the unique key also stops two at the same time."""
    try:
        db.flush()
    except IntegrityError as error:
        name = getattr(getattr(error.orig, "diag", None), "constraint_name", None)
        db.rollback()
        if name == "uq_variants_sku":
            raise conflict("sku_taken") from error
        if name in (
            "uq_variants_product_id_options",
            "uq_variants_bike_id_size_finish",
        ):
            raise conflict("options_taken") from error
        raise


def forget_weight_source(product: CatalogueProduct, sku: str) -> None:
    """The maker's evidence no longer stands behind a weight that staff typed."""
    sources = product.provenance.get("variant_weight_sources")
    if isinstance(sources, dict) and sku in sources:
        product.provenance = {
            **product.provenance,
            "variant_weight_sources": {
                other: source for other, source in sources.items() if other != sku
            },
        }


@router.post("/products", status_code=201, dependencies=mutation)
def create_product(
    data: ProductCreate, db: Database, user: Administrator, locale: Locale = "vi"
) -> Product:
    if locked_category(db, data.category).retired:
        raise conflict("category_retired")
    if data.slug == "new":  # /admin/products/new is the form that adds a product.
        raise conflict("slug_taken")
    bike_id = None
    if data.kind == "bike":
        bike_id = db.scalar(
            insert(Bike)
            .values(slug=data.slug, category=data.category)
            .on_conflict_do_nothing()
            .returning(Bike.id)
        )
        if bike_id is None:
            raise conflict("slug_taken")
    product = db.scalar(
        insert(CatalogueProduct)
        .values(
            slug=data.slug,
            kind=data.kind,
            category=data.category,
            bike_id=bike_id,
        )
        .on_conflict_do_nothing(index_elements=[CatalogueProduct.slug])
        .returning(CatalogueProduct)
    )
    if product is None:
        raise conflict("slug_taken")
    db.add_all(
        ProductTranslation(product_id=product.id, locale=code, **copy.model_dump())
        for code, copy in (("vi", data.vi), ("en", data.en))
    )
    set_brand(db, product, data.brand_code)
    set_tags(db, product, data.tags)
    db.flush()
    audit_change(
        db,
        user.id,
        "product.create",
        subject_id=product.id,
        target=product_names(db, product.id),
        changes=changed(None, product_facts(db, product)),
    )
    result = product_view(db, product, user, locale)
    db.commit()
    return result


@router.get("/products/{slug}/skus")
def skus(slug: str, db: Database, user: Administrator) -> Skus:
    product = db.scalar(select(CatalogueProduct).where(CatalogueProduct.slug == slug))
    if product is None:
        raise HTTPException(404, "Product not found")
    return sku_list(db, product)


@router.post("/products/{slug}/skus", status_code=201, dependencies=mutation)
def create_sku(slug: str, data: SkuCreate, db: Database, user: Administrator) -> Skus:
    product = locked_product(db, slug)
    # Adding takes nothing from the other administrator, so it leaves the revision.
    if product.revision != data.revision:
        raise conflict("product_changed", revision=product.revision)
    if (
        db.scalar(select(PreOwnedBike.id).where(PreOwnedBike.product_id == product.id))
        is not None
    ):
        raise conflict("pre_owned_single_unit")
    check_code(db, data.sku)
    row = Variant(
        product_id=product.id,
        bike_id=product.bike_id,
        sku=data.sku,
        price_vnd=data.price_vnd,
        weight_grams=data.weight_grams,
        archived=False,
    )
    set_options(db, product, row, data.size, data.colour)
    db.add(row)
    flush_sku(db)
    db.add_all(
        Inventory(store_id=store, variant_id=row.id)
        for store in db.scalars(select(Store.id))
    )
    audit_change(
        db,
        user.id,
        "sku.create",
        subject_id=row.id,
        target=product_names(db, product.id, row.sku),
        changes=changed(None, sku_facts(row)),
    )
    result = sku_list(db, product)
    db.commit()
    return result


def require_price_confirmation(old: int | None, new: int, confirmed: bool) -> None:
    if old and 2 * abs(new - old) > old and not confirmed:
        raise conflict("big_price_change", price_vnd=old)


@router.patch("/products/{slug}/skus/{variant_id}", dependencies=mutation)
def edit_sku(
    slug: str,
    variant_id: Annotated[int, Path(gt=0, le=2_147_483_647)],
    data: SkuUpdate,
    db: Database,
    user: Administrator,
) -> Skus:
    # An order locks its SKUs and then their products, so this does too.
    row = db.scalar(
        select(Variant)
        .join(CatalogueProduct, CatalogueProduct.id == Variant.product_id)
        .where(Variant.id == variant_id, CatalogueProduct.slug == slug)
        .with_for_update(of=Variant)
    )
    if row is None:
        raise HTTPException(404, "SKU not found")
    product = locked_product(db, slug)
    if row.revision != data.revision:
        raise conflict("sku_changed", revision=row.revision)
    target, before = product_names(db, product.id, row.sku), sku_facts(row)
    size, colour = row.options.get("size", ""), row.options.get("finish", "")
    wanted = (
        data.sku or row.sku,
        size if data.size is None else data.size,
        colour if data.colour is None else data.colour,
    )
    if wanted != (row.sku, size, colour):
        fixed = next(
            item.fixed for item in sku_list(db, product).skus if item.id == row.id
        )
        if fixed:
            raise conflict("sku_fixed", reason=fixed)
        if wanted[0].lower() != row.sku.lower():
            check_code(db, wanted[0], row.id)
        if wanted[0] != row.sku:
            rename_in_decisions(db, product.id, row.sku, wanted[0])
        row.sku = wanted[0]
        set_options(db, product, row, *wanted[1:])
    if data.price_vnd is not None:
        require_price_confirmation(row.price_vnd, data.price_vnd, data.big_change)
        row.price_vnd = data.price_vnd
    if data.weight_grams is not None and data.weight_grams != row.weight_grams:
        row.weight_grams = data.weight_grams
        forget_weight_source(product, row.sku)
    if data.archived is not None:
        row.archived = data.archived
    changes = changed(before, sku_facts(row))
    if changes:
        row.revision += 1
        flush_sku(db)
        if product.lifecycle == "active":
            gone = missing_for_sale(db, product)
            # An imported product may have no price at all; this only keeps the last one.
            last_price = data.archived and row.price_vnd is not None and "price" in gone
            if "sku" in gone or last_price:
                raise conflict("last_sku")
        audit_change(
            db,
            user.id,
            "sku.edit",
            subject_id=row.id,
            target=target,
            changes=changes,
        )
    result = sku_list(db, product)
    db.commit()
    return result
