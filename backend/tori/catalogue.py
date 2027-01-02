import csv
import os
import re
from base64 import b64encode
from collections.abc import Sequence
from datetime import date, datetime
from decimal import Decimal
from functools import cache
from html import escape
from pathlib import Path
from textwrap import shorten
from typing import Annotated, Any, Literal, cast
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from pydantic import (
    BaseModel,
    ConfigDict,
    HttpUrl,
    JsonValue,
    StringConstraints,
    field_validator,
    model_validator,
)
from sqlalchemy import (
    ColumnElement,
    Select,
    Subquery,
    and_,
    case,
    func,
    null,
    or_,
    select,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import InstrumentedAttribute, defer

from tori.accents import fold, folded
from tori.availability import StoreCode, sellable_quantity, variants_in_stock
from tori.colours import Colour, in_colour, plain_colours
from tori.db import Database
from tori.discounts import charge_maximum
from tori.models import (
    AdminAuditEvent,
    Bike,
    Brand,
    ExchangeRate,
    Inventory,
    PreOwnedBike,
    Product,
    ProductCategory,
    ProductFinish,
    ProductMedia,
    ProductPhoto,
    ProductTag,
    ProductTagLink,
    ProductTranslation,
    ProductVideo,
    Store,
    Variant,
)
from tori.popularity import popularity
from tori.rates import charge_minor, database_time, latest_rate, local_time
from tori.real_catalogue import read_variant_weights

router = APIRouter()
Language = Literal["vi", "en"]
CatalogueSort = Literal["default", "popular", "price_asc", "price_desc"]


class RateView(BaseModel):
    # Every answer has all fields, so the API's schema lists them as required.
    model_config = ConfigDict(
        from_attributes=True, json_schema_serialization_defaults_required=True
    )

    source: str
    effective_on: date
    # None only when read from the saved cart of an older order or quote.
    vnd_per_usd: Decimal | None = None


Kind = Literal["bike", "accessory", "helmet", "part", "tool", "wear", "electronics"]


class PreOwnedCard(BaseModel):
    unit_code: str
    condition_grade: str
    store_id: int
    warranty_months: int


class PreOwnedDetail(PreOwnedCard):
    condition: str
    inspection_checks: dict[str, str]
    frame_serial: str | None
    inspected_at: datetime


class BikeCard(BaseModel):
    kind: Kind
    slug: str
    category: str
    category_name: str
    name: str
    brand: str | None
    demo: bool
    revision: int
    poster_path: str | None
    from_price_vnd: int | None
    from_price_usd_minor: int | None
    price_converted: bool
    sizes: list[str]
    # The filter's plain colours, not the maker's names.
    colours: list[Colour]
    # With a colour filter: the maker's names of the finishes it found.
    finishes: list[str]
    usd_rate: RateView | None
    available: int
    # How well a search found it, 0 is best; None without a search.
    search_rank: int | None
    pre_owned: PreOwnedCard | None = None


class EstimatedWeight(BaseModel):
    grams: int
    source_name: str
    source_url: HttpUrl
    accessed_on: date


@cache
def estimated_weights() -> dict[str, EstimatedWeight]:
    data = Path(__file__).resolve().parents[1] / "data"
    evidence = read_variant_weights(data / "weights.csv")
    estimates = {}
    with (data / "weight-comparisons.csv").open(newline="", encoding="utf-8") as file:
        for row in csv.DictReader(file):
            source = evidence[row["source_sku"]]
            slug = row["product_slug"]
            if slug in estimates or source.weight_basis != "bare":
                raise ValueError(f"Invalid weight comparison for {slug}")
            estimates[slug] = EstimatedWeight(
                grams=(source.source_grams * 11 + 5) // 10,
                source_name=row["source_name"],
                source_url=HttpUrl(source.url),
                accessed_on=source.access_date,
            )
    return estimates


class VariantView(BaseModel):
    sku: str
    size: str | None
    finish: str | None
    options: dict[str, str]
    paint_hex: str | None
    media: "MediaView | None"
    price_vnd: int | None
    purchasable: bool
    price_usd_minor: int | None
    available: int
    # Without a recorded weight there is no delivery fee, so the shop cannot ship it.
    pickup_only: bool
    estimated_weight: EstimatedWeight | None = None
    revision: int


class MediaView(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    version: str
    glb_path: str | None
    poster_path: str
    angle_paths: list[str]
    usdz_path: str | None
    reference_size: str | None


class MakerNote(BaseModel):
    model_config = ConfigDict(extra="forbid")

    vi: Annotated[str, StringConstraints(strip_whitespace=True, max_length=5000)] = ""
    en: Annotated[str, StringConstraints(strip_whitespace=True, max_length=5000)] = ""
    source_url: HttpUrl
    accessed_on: date

    @field_validator("accessed_on", mode="before")
    @classmethod
    def calendar_date(cls, value: object) -> object:
        if (
            not isinstance(value, str)
            or re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value) is None
        ):
            raise ValueError("Use a calendar date in YYYY-MM-DD format")
        return value

    @model_validator(mode="after")
    def has_text(self) -> "MakerNote":
        if not (self.vi or self.en):
            raise ValueError("A maker note needs text in at least one language")
        return self


class PublicMakerNote(BaseModel):
    text: str
    source_url: HttpUrl
    accessed_on: date


def public_maker_note(
    raw: dict[str, JsonValue] | None, locale: Language
) -> PublicMakerNote | None:
    if raw is None:
        return None
    note = MakerNote.model_validate(raw)
    text = note.vi if locale == "vi" else note.en
    return (
        PublicMakerNote(
            text=text, source_url=note.source_url, accessed_on=note.accessed_on
        )
        if text
        else None
    )


class Recall(BaseModel):
    title: str
    text: str
    check: str
    inquiry: str = "https://www.trekbikes.com/us/en_US/marlin-recall-inquiry/"
    source: str = (
        "https://www.cpsc.gov/Recalls/2027/Trek-Bicycle-Recalls-Marlin-Bicycles-"
        "Due-to-Risk-of-Serious-Injury-from-Fall-Hazard"
    )


marlin_recall = {
    "vi": Recall(
        title="Thông báo thu hồi · 10/12/2026",
        text=(
            "Tại Mỹ và Canada, một số xe Trek Marlin 4, 5, 6 và 7 đời 2026–2027 "
            "thuộc diện thu hồi. Chưa rõ xe bán tại Việt Nam có thuộc diện này không. "
            "Ống cổ khung có thể nứt khiến phuộc trước tách khỏi khung, gây té ngã "
            "và chấn thương nghiêm trọng. Hãy kiểm tra số sê-ri trước khi đi xe. Nếu xe "
            "thuộc diện thu hồi, ngừng đi xe ngay và liên hệ đại lý Trek ủy quyền để đổi "
            "xe miễn phí."
        ),
        check="Kiểm tra số sê-ri (WTU) tại Trek",
    ),
    "en": Recall(
        title="Recall notice · 10 December 2026",
        text=(
            "The US and Canadian recall covers certain 2026 and 2027 Trek Marlin "
            "4, 5, 6 and 7 bikes. It is unclear whether bikes sold in Vietnam are "
            "included. The head tube can crack and the fork can separate from the "
            "frame, risking a fall and serious injury. Check the serial number before "
            "riding. If recalled, stop riding immediately and contact an authorized Trek "
            "dealer for a free replacement bike."
        ),
        check="Check the serial number (WTU) at Trek",
    ),
}


class BikeDetail(BaseModel):
    recall: Recall | None = None
    kind: Kind
    provenance: dict[str, JsonValue]
    slug: str
    category: str
    category_name: str
    name: str
    brand: str | None = None
    description: str
    box_contents: PublicMakerNote | None = None
    assembly: PublicMakerNote | None = None
    demo: bool
    revision: int
    specs: dict[str, Any]
    usd_rate: RateView | None
    card_limit_vnd: int = charge_maximum
    variants: list[VariantView]
    media: MediaView | None
    photos: list["PublicPhoto"]
    video: "OfficialVideo | None" = None
    pre_owned: PreOwnedDetail | None = None


def pre_owned_card(row: PreOwnedBike | None) -> PreOwnedCard | None:
    if row is None:
        return None
    return PreOwnedCard(
        unit_code=row.unit_code,
        condition_grade=row.condition_grade,
        store_id=row.store_id,
        warranty_months=row.warranty_months,
    )


class OfficialVideo(BaseModel):
    provider: Literal["self", "youtube", "vimeo"]
    embed_url: str
    source_url: str
    title: str
    poster_path: str | None = None
    rights_record: str


class PublicPhoto(BaseModel):
    url: str
    alt: str


class PublicCategory(BaseModel):
    code: str
    name: str


class PublicTag(BaseModel):
    code: str
    name: str


def photo_url(photo_id: UUID) -> str:
    return f"/api/catalogue/photos/{photo_id}"


def photo_query(
    product_id: int | InstrumentedAttribute[int],
) -> Select[ProductPhoto]:
    return (
        select(ProductPhoto)
        .where(ProductPhoto.product_id == product_id, ProductPhoto.retired.is_(False))
        .order_by(ProductPhoto.position, ProductPhoto.id)
        .correlate(Product)
    )


def category_label(locale: Language) -> InstrumentedAttribute[str]:
    return ProductCategory.name_vi if locale == "vi" else ProductCategory.name_en


def tag_label(locale: Language) -> InstrumentedAttribute[str]:
    return ProductTag.name_vi if locale == "vi" else ProductTag.name_en


def public_brand_name() -> ColumnElement[str | None]:
    """Single source of truth for a product's public brand name.

    Products linked to a Brand row always follow that row (showing its current
    name while active and hiding it while retired); only unlinked legacy rows
    fall back to provenance["brand"].
    """
    provenance_brand = case(
        (
            func.jsonb_typeof(Product.provenance["brand"]) == "string",
            func.nullif(func.btrim(Product.provenance["brand"].astext), ""),
        ),
        else_=None,
    )
    return case(
        (
            Product.brand_code.is_not(None),
            case((Brand.retired.is_(False), Brand.name), else_=None),
        ),
        else_=provenance_brand,
    )


@router.get("/catalogue/brands")
def public_brands(db: Database) -> list[str]:
    """Active makers of the products on sale, falling back to source records."""
    brand_name = public_brand_name()
    return [
        name
        for name in db.scalars(
            select(brand_name)
            .select_from(Product)
            .outerjoin(Brand, Product.brand_code == Brand.code)
            .where(Product.lifecycle == "active", brand_name.is_not(None))
            .distinct()
            .order_by(brand_name)
        )
        if name is not None
    ]


@router.get("/catalogue/brand-name")
def current_brand_name(
    db: Database, name: Annotated[str, Query(max_length=180)]
) -> str | None:
    """The brand behind a filter address that may hold a name from before a rename."""
    shown = public_brands(db)
    if name in shown:
        return name
    # Only the change log remembers the old names.
    renamed = db.scalar(
        select(Brand.name)
        .join(AdminAuditEvent, AdminAuditEvent.subject_id == Brand.code)
        .where(
            AdminAuditEvent.action == "brand.update",
            AdminAuditEvent.changes["name"][0].astext == name,
        )
        .order_by(AdminAuditEvent.id.desc())
        .limit(1)
    )
    return renamed if renamed in shown else None


@router.get("/catalogue/tags")
def public_tags(db: Database, locale: Language = "vi") -> list[PublicTag]:
    products = (
        select(ProductTagLink.product_id)
        .join(Product, Product.id == ProductTagLink.product_id)
        .where(
            ProductTagLink.tag_code == ProductTag.code,
            Product.lifecycle == "active",
        )
    )
    label = tag_label(locale)
    rows = db.execute(
        select(ProductTag.code, label)
        .where(ProductTag.retired.is_(False), products.exists())
        .order_by(label, ProductTag.code)
    )
    return [PublicTag(code=code, name=name) for code, name in rows]


@router.get("/catalogue/categories")
def public_categories(
    db: Database, locale: Language = "vi", kind: Kind | None = None
) -> list[PublicCategory]:
    products = select(Product.id).where(
        Product.category == ProductCategory.code, Product.lifecycle == "active"
    )
    if kind is not None:
        products = products.where(Product.kind == kind)
    label = category_label(locale)
    rows = db.execute(
        select(ProductCategory.code, label)
        .where(ProductCategory.retired.is_(False), products.exists())
        .order_by(label, ProductCategory.code)
    )
    return [PublicCategory(code=code, name=name) for code, name in rows]


stock_by_variant = (
    select(
        Inventory.variant_id,
        func.sum(sellable_quantity()).label("quantity"),
    )
    .join(Variant, Variant.id == Inventory.variant_id)
    .join(Product, Product.id == Variant.product_id)
    .group_by(Inventory.variant_id)
)
availability = stock_by_variant.subquery()
quantity = func.coalesce(availability.c.quantity, 0)
size_option = Variant.options["size"].astext
finish_name = Variant.options["finish"].astext
finish_option = func.lower(finish_name)
visible_variants = Variant.archived.is_(False)
variant_media_id = (
    select(ProductMedia.id)
    .where(
        ProductMedia.product_id == Variant.product_id,
        or_(
            ProductMedia.finish_name == Variant.finish_name,
            ProductMedia.finish_name.is_(None),
        ),
        ProductMedia.photo_reviewed_at.is_not(None),
    )
    .order_by(ProductMedia.finish_name.is_not(None).desc(), ProductMedia.id.desc())
    .limit(1)
    .correlate(Variant)
    .scalar_subquery()
)


def media_view(row: ProductMedia | None) -> MediaView | None:
    if row is None:
        return None
    return MediaView(
        id=row.id,
        version=row.version,
        poster_path=row.poster_path,
        angle_paths=row.angle_paths,
        reference_size=row.reference_size,
        glb_path=row.glb_path if row.reviewed_at is not None else None,
        usdz_path=row.usdz_path if row.reviewed_at is not None else None,
    )


def catalogue_poster(product: Product, finish: str | None = None) -> str | None:
    """The first photo of the source record, one of this colour if it names colours."""
    return source_poster(product.provenance, finish)


def source_poster(
    provenance: dict[str, JsonValue], finish: str | None = None
) -> str | None:
    listed = provenance.get("photos")
    if not isinstance(listed, list):
        return None
    photos = [photo for photo in listed if isinstance(photo, dict)]
    if finish:
        photos.sort(key=lambda photo: photo.get("color") != finish)
    for photo in photos:
        url = photo.get("url")
        if isinstance(url, str) and url.startswith("/photos/"):
            return url
    return None


def price_converted(provenance: dict[str, JsonValue]) -> bool:
    price = provenance.get("price")
    return isinstance(price, dict) and price.get("converted") is True


def catalogue_rate(db: Database, locale: Language) -> ExchangeRate | None:
    if locale == "en":
        return latest_rate(db, database_time(db).astimezone(local_time).date())
    return None


def search_matches(words: list[str]) -> Subquery:
    """Products with every word at the start of one of theirs, and how good a match."""
    names = (
        select(func.string_agg(ProductTranslation.name, "\n"))
        .where(ProductTranslation.product_id == Product.id)
        .scalar_subquery()
    )
    skus = (
        select(func.string_agg(Variant.sku, " "))
        .where(Variant.product_id == Product.id, visible_variants)
        .scalar_subquery()
    )
    # Names are the makers' own, so "xe đạp" and "khóa" are only in the kind of product.
    kinds = func.concat_ws(
        " ",
        ProductCategory.name_vi,
        ProductCategory.name_en,
        case((Product.kind == "bike", "xe đạp bike")),
    )
    text = (
        select(
            Product.id,
            folded(names).label("names"),
            # The brand the customer sees, not the one of the source record.
            folded(public_brand_name()).label("brand"),
            # Codes have no accents, and taking those off is the slow part.
            func.lower(skus).label("skus"),
            folded(kinds).label("kinds"),
        )
        .join(ProductCategory, ProductCategory.code == Product.category)
        .outerjoin(Brand, Brand.code == Product.brand_code)
        .where(Product.lifecycle == "active")
        .cte("search_text")
        .prefix_with("MATERIALIZED")
    )
    columns = (text.c.names, text.c.brand, text.c.skus, text.c.kinds)
    # Letters and digits only, so no word can hold a sign of the pattern.
    tiers = [
        and_(
            *(
                func.concat_ws(" ", *columns[:count]).regexp_match(
                    f"(^|[^[:alnum:]]){word}"
                )
                for word in words
            )
        )
        for count in range(1, len(columns) + 1)
    ]
    name_start = text.c.names.regexp_match("(^|\n)" + "[^[:alnum:]]+".join(words))
    ranks = [name_start, *tiers]
    return (
        select(
            text.c.id,
            case(*((tier, rank) for rank, tier in enumerate(ranks))).label("rank"),
        )
        .where(tiers[-1])
        .subquery()
    )


def all_categories() -> None:
    """Keeps a parameter out of the query string: only code of the shop narrows by it."""


def list_catalogue(
    db: Database,
    locale: Language = "vi",
    kind: Kind | None = None,
    category: Annotated[str | None, Query(max_length=80)] = None,
    size: Annotated[str | None, Query(max_length=30)] = None,
    min_price_vnd: Annotated[int | None, Query(ge=0, le=2**63 - 1)] = None,
    max_price_vnd: Annotated[int | None, Query(ge=0, le=2**63 - 1)] = None,
    in_stock: bool = False,
    limit: Annotated[int, Query(ge=1, le=500)] = 24,
    offset: Annotated[int, Query(ge=0, le=2**31 - 1)] = 0,
    store: StoreCode | None = None,
    sort: CatalogueSort = "default",
    q: Annotated[str | None, Query(max_length=80)] = None,
    brand: Annotated[str | None, Query(max_length=180)] = None,
    colour: Colour | None = None,
    pre_owned: bool | None = None,
    categories: Annotated[Sequence[str] | None, Depends(all_categories)] = None,
    slugs: Annotated[Sequence[str] | None, Depends(all_categories)] = None,
) -> list[BikeCard]:
    if (
        min_price_vnd is not None
        and max_price_vnd is not None
        and min_price_vnd > max_price_vnd
    ):
        raise HTTPException(422, "Minimum price exceeds maximum price")
    words = list(dict.fromkeys(re.findall(r"[^\W_]+", fold(q or ""))))
    if q and q.strip() and not words:
        return []
    # With a store, stock means the stock of that store alone.
    shelf = availability
    if store is not None:
        shelf = (
            stock_by_variant.join(Store, Store.id == Inventory.store_id)
            .where(Store.code == store)
            .subquery()
        )
    on_shelf = func.coalesce(shelf.c.quantity, 0)
    label = category_label(locale)
    poster = (
        photo_query(Product.id)
        .with_only_columns(ProductPhoto.id)
        .limit(1)
        .scalar_subquery()
    )
    price = func.min(Variant.price_vnd)
    ordering = (
        price.asc().nulls_last() if sort == "price_asc" else price.desc().nulls_last()
    )
    # Not the whole source record and specs: they are four times what the cards need.
    source = func.jsonb_build_object(
        "photos",
        Product.provenance["photos"],
        "price",
        Product.provenance["price"],
        type_=JSONB,
    )
    matches = search_matches(words) if words else None
    rank = matches.c.rank if matches is not None else null()
    brand_name = public_brand_name()
    query = (
        select(
            Product,
            source,
            Bike.demo,
            ProductTranslation.name,
            label,
            poster,
            price,
            func.sum(on_shelf),
            func.array_agg(size_option.distinct()).filter(size_option != ""),
            func.array_agg(finish_name.distinct()).filter(finish_name != ""),
            brand_name,
            rank,
            PreOwnedBike,
        )
        .options(defer(Product.provenance), defer(Product.specs))
        .outerjoin(Bike, Product.bike_id == Bike.id)
        .outerjoin(Brand, Product.brand_code == Brand.code)
        .outerjoin(PreOwnedBike, PreOwnedBike.product_id == Product.id)
        .join(ProductCategory, Product.category == ProductCategory.code)
        .join(ProductTranslation, ProductTranslation.product_id == Product.id)
        .join(Variant, Variant.product_id == Product.id)
        .outerjoin(shelf, shelf.c.variant_id == Variant.id)
        .where(
            Product.lifecycle == "active",
            ProductTranslation.locale == locale,
            visible_variants,
        )
        .group_by(
            Product.id,
            Bike.demo,
            ProductTranslation.name,
            label,
            Brand.name,
            Brand.retired,
            PreOwnedBike.id,
        )
        .limit(limit)
        .offset(offset)
    )
    # An order the customer chose comes before how good a match is.
    if sort == "popular":
        popular = popularity()
        query = (
            query.outerjoin(popular, popular.c.product_id == Product.id)
            .group_by(popular.c.score)
            .order_by(func.coalesce(popular.c.score, 0).desc())
        )
    elif sort != "default":
        query = query.order_by(ordering)
    if matches is not None:
        query = (
            query.join(matches, matches.c.id == Product.id)
            .group_by(rank)
            .order_by(rank)
        )
    query = query.order_by(Product.slug)
    if kind is not None:
        query = query.where(Product.kind == kind)
    if category is not None:
        query = query.where(Product.category == category)
    if categories is not None:
        query = query.where(Product.category.in_(categories))
    if slugs is not None:
        query = query.where(Product.slug.in_(slugs))
    if size is not None:
        query = query.where(size_option == size)
    if brand is not None:
        query = query.where(brand_name == brand)
    if colour is not None:
        query = query.where(in_colour(finish_option, colour))
    if pre_owned is True:
        query = query.where(PreOwnedBike.id.is_not(None))
    elif pre_owned is False:
        query = query.where(PreOwnedBike.id.is_(None))
    if min_price_vnd is not None:
        query = query.where(Variant.price_vnd >= min_price_vnd)
    if max_price_vnd is not None:
        query = query.where(Variant.price_vnd <= max_price_vnd)
    if in_stock or store is not None:
        query = query.where(on_shelf > 0)
    rate = catalogue_rate(db, locale)
    rate_view = RateView.model_validate(rate) if rate else None
    return [
        BikeCard(
            kind=cast(Kind, product.kind),
            slug=product.slug,
            category=product.category,
            category_name=category_name,
            name=name,
            search_rank=match_rank,
            brand=resolved_brand,
            demo=bool(demo),
            revision=product.revision,
            poster_path=photo_url(photo_id)
            if photo_id is not None
            else source_poster(provenance),
            from_price_vnd=price,
            from_price_usd_minor=charge_minor(price, rate)
            if rate and price is not None
            else None,
            price_converted=price_converted(provenance),
            sizes=list(sizes or []),
            colours=plain_colours(finishes or []),
            finishes=list(finishes or []) if colour is not None else [],
            usd_rate=rate_view,
            available=stock,
            pre_owned=pre_owned_card(resale),
        )
        for (
            product,
            provenance,
            demo,
            name,
            category_name,
            photo_id,
            price,
            stock,
            sizes,
            finishes,
            resolved_brand,
            match_rank,
            resale,
        ) in db.execute(query)
    ]


def every_card(
    db: Database, locale: Language, *, in_stock: bool = False
) -> list[BikeCard]:
    # One query: each page of the list adds up the stock of the whole shop again.
    return list_catalogue(db, locale, in_stock=in_stock, limit=2**31 - 1)


@router.get("/bikes")
def list_bikes(
    db: Database,
    locale: Language = "vi",
    category: Annotated[str | None, Query(max_length=80)] = None,
    size: Annotated[str | None, Query(max_length=30)] = None,
    min_price_vnd: Annotated[int | None, Query(ge=0, le=2**63 - 1)] = None,
    max_price_vnd: Annotated[int | None, Query(ge=0, le=2**63 - 1)] = None,
    in_stock: bool = False,
    limit: Annotated[int, Query(ge=1, le=500)] = 24,
    offset: Annotated[int, Query(ge=0, le=2**31 - 1)] = 0,
    store: StoreCode | None = None,
    sort: CatalogueSort = "default",
    q: Annotated[str | None, Query(max_length=80)] = None,
    brand: Annotated[str | None, Query(max_length=180)] = None,
    colour: Colour | None = None,
    pre_owned: bool | None = None,
) -> list[BikeCard]:
    return list_catalogue(
        db,
        locale,
        "bike",
        category,
        size,
        min_price_vnd,
        max_price_vnd,
        in_stock,
        limit,
        offset,
        store,
        sort=sort,
        q=q,
        brand=brand,
        colour=colour,
        pre_owned=pre_owned,
    )


router.add_api_route("/products", list_catalogue, methods=["GET"])


def product_detail(
    slug: str, db: Database, locale: Language, *, bikes_only: bool = False
) -> BikeDetail:
    brand_name = public_brand_name()
    query = (
        select(
            Product,
            Bike.demo,
            ProductTranslation,
            category_label(locale),
            brand_name,
            PreOwnedBike,
        )
        .outerjoin(Bike, Product.bike_id == Bike.id)
        .outerjoin(Brand, Product.brand_code == Brand.code)
        .outerjoin(PreOwnedBike, PreOwnedBike.product_id == Product.id)
        .join(ProductCategory, Product.category == ProductCategory.code)
        .join(ProductTranslation, ProductTranslation.product_id == Product.id)
        .where(
            Product.lifecycle == "active",
            Product.slug == slug,
            ProductTranslation.locale == locale,
        )
    )
    if bikes_only:
        query = query.where(Product.kind == "bike")
    result = db.execute(query).one_or_none()
    if result is None:
        raise HTTPException(404, "Product not found")
    product, demo, translation, category_name, resolved_brand, resale = result
    estimate = estimated_weights().get(product.slug)
    photo_rows = db.scalars(photo_query(product.id))
    rate = catalogue_rate(db, locale)
    # Only this product's stock, not a sum over the whole shop.
    shelf = stock_by_variant.where(Variant.product_id == product.id).subquery()
    on_shelf = func.coalesce(shelf.c.quantity, 0)
    rows = db.execute(
        select(
            Variant,
            on_shelf,
            Variant.id.in_(variants_in_stock()),
            ProductFinish.paint_hex,
            ProductMedia,
        )
        .outerjoin(shelf, shelf.c.variant_id == Variant.id)
        .outerjoin(
            ProductFinish,
            (ProductFinish.product_id == Variant.product_id)
            & (ProductFinish.name == Variant.finish_name),
        )
        .outerjoin(ProductMedia, ProductMedia.id == variant_media_id)
        .where(Variant.product_id == product.id, visible_variants)
        .order_by(Variant.sku)
    )
    variants = [
        VariantView(
            sku=variant.sku,
            size=variant.options.get("size") or None,
            finish=variant.options.get("finish") or None,
            options={key: value for key, value in variant.options.items() if value},
            paint_hex=paint_hex,
            price_vnd=variant.price_vnd,
            price_usd_minor=charge_minor(variant.price_vnd, rate)
            if rate and variant.price_vnd is not None
            else None,
            purchasable=purchasable,
            available=stock,
            pickup_only=variant.weight_grams is None,
            estimated_weight=estimate if variant.weight_grams is None else None,
            revision=variant.revision,
            media=media_view(media),
        )
        for variant, stock, purchasable, paint_hex, media in rows
    ]
    display_variant = next(
        (item for item in variants if item.available > 0),
        variants[0] if variants else None,
    )
    video_row = db.get(ProductVideo, product.id)
    video = (
        OfficialVideo(
            provider=cast(Literal["self", "youtube", "vimeo"], video_row.provider),
            embed_url=video_row.embed_url,
            source_url=video_row.source_url,
            title=video_row.title_vi if locale == "vi" else video_row.title_en,
            poster_path=video_row.poster_path,
            rights_record=video_row.rights_record,
        )
        if video_row is not None
        else None
    )
    return BikeDetail(
        recall=marlin_recall[locale] if product.slug == "trek-marlin-6-gen-3" else None,
        kind=cast(Kind, product.kind),
        provenance=product.provenance,
        slug=product.slug,
        category=product.category,
        category_name=category_name,
        name=translation.name,
        brand=resolved_brand,
        description=translation.description,
        box_contents=public_maker_note(product.box_contents, locale)
        if product.kind == "bike"
        else None,
        assembly=public_maker_note(product.assembly, locale)
        if product.kind == "bike"
        else None,
        demo=bool(demo),
        revision=product.revision,
        specs=product.specs,
        usd_rate=RateView.model_validate(rate) if rate else None,
        media=display_variant.media if display_variant else None,
        photos=[
            PublicPhoto(
                url=photo_url(row.id), alt=row.alt_vi if locale == "vi" else row.alt_en
            )
            for row in photo_rows
        ],
        video=video,
        pre_owned=(
            PreOwnedDetail(
                unit_code=resale.unit_code,
                condition_grade=resale.condition_grade,
                store_id=resale.store_id,
                warranty_months=resale.warranty_months,
                condition=resale.condition_vi
                if locale == "vi"
                else resale.condition_en,
                inspection_checks=resale.inspection_checks,
                frame_serial=resale.frame_serial,
                inspected_at=resale.inspected_at,
            )
            if resale is not None
            else None
        ),
        variants=variants,
    )


@router.get("/products/{slug}/similar")
def similar_products(
    slug: str,
    db: Database,
    locale: Language = "vi",
    limit: Annotated[int, Query(ge=1, le=12)] = 4,
) -> list[BikeCard]:
    """Return active, in-stock alternatives in the same kind and category."""
    source = db.scalar(
        select(Product).where(Product.slug == slug, Product.lifecycle == "active")
    )
    if source is None:
        raise HTTPException(404, "Product not found")
    source_price = db.scalar(
        select(func.min(Variant.price_vnd)).where(
            Variant.product_id == source.id, visible_variants
        )
    )
    label = category_label(locale)
    poster = (
        photo_query(Product.id)
        .with_only_columns(ProductPhoto.id)
        .limit(1)
        .scalar_subquery()
    )

    query = (
        select(
            Product,
            Bike.demo,
            ProductTranslation.name,
            label,
            poster,
            func.min(Variant.price_vnd),
            func.sum(quantity),
            func.array_agg(size_option.distinct()).filter(size_option != ""),
            func.array_agg(finish_option.distinct()).filter(finish_option != ""),
            public_brand_name(),
            PreOwnedBike,
        )
        .outerjoin(Bike, Product.bike_id == Bike.id)
        .outerjoin(Brand, Product.brand_code == Brand.code)
        .outerjoin(PreOwnedBike, PreOwnedBike.product_id == Product.id)
        .join(ProductCategory, Product.category == ProductCategory.code)
        .join(ProductTranslation, ProductTranslation.product_id == Product.id)
        .join(Variant, Variant.product_id == Product.id)
        .outerjoin(availability, availability.c.variant_id == Variant.id)
        .where(
            Product.lifecycle == "active",
            Product.id != source.id,
            Product.kind == source.kind,
            Product.category == source.category,
            ProductTranslation.locale == locale,
            visible_variants,
            quantity > 0,
        )
        .group_by(
            Product.id,
            Bike.demo,
            ProductTranslation.name,
            label,
            Brand.name,
            Brand.retired,
            PreOwnedBike.id,
        )
        .limit(limit)
    )
    if source_price is not None:
        query = query.order_by(
            func.abs(func.min(Variant.price_vnd) - source_price).nulls_last(),
            Product.slug,
        )
    else:
        query = query.order_by(Product.slug)
    rows = list(db.execute(query))

    rate = catalogue_rate(db, locale)
    rate_view = RateView.model_validate(rate) if rate else None
    return [
        BikeCard(
            kind=cast(Kind, product.kind),
            slug=product.slug,
            category=product.category,
            category_name=category_name,
            name=name,
            brand=brand,
            demo=bool(demo),
            revision=product.revision,
            poster_path=photo_url(photo_id)
            if photo_id is not None
            else catalogue_poster(product),
            from_price_vnd=price,
            from_price_usd_minor=charge_minor(price, rate)
            if rate and price is not None
            else None,
            price_converted=price_converted(product.provenance),
            sizes=list(sizes or []),
            colours=plain_colours(finishes or []),
            finishes=[],
            usd_rate=rate_view,
            available=stock,
            search_rank=None,
            pre_owned=pre_owned_card(resale),
        )
        for (
            product,
            demo,
            name,
            category_name,
            photo_id,
            price,
            stock,
            sizes,
            finishes,
            brand,
            resale,
        ) in rows
    ]


@router.get("/products/{slug}")
def get_product(slug: str, db: Database, locale: Language = "vi") -> BikeDetail:
    return product_detail(slug, db, locale)


@router.get("/bikes/{slug}")
def bike_detail(slug: str, db: Database, locale: Language = "vi") -> BikeDetail:
    return product_detail(slug, db, locale, bikes_only=True)


@router.get("/share/{section}/{slug}", status_code=204, include_in_schema=False)
def share_tags(section: Literal["bikes", "gear"], slug: str, db: Database) -> Response:
    """The head tags of a product page, which Caddy writes into the page it sends.

    Link previews run no scripts and have no language setting: they get Vietnamese.
    """
    query = (
        select(Product, ProductTranslation)
        .join(ProductTranslation, ProductTranslation.product_id == Product.id)
        .where(
            Product.lifecycle == "active",
            Product.slug == slug,
            ProductTranslation.locale == "vi",
        )
    )
    if section == "bikes":
        query = query.where(Product.kind == "bike")
    found = db.execute(query).one_or_none()
    if found is None:
        raise HTTPException(404, "Product not found")
    product, translation = found
    origin = os.environ.get("APP_ORIGIN", "http://localhost:5173").rstrip("/")
    photo = db.scalars(photo_query(product.id)).first()
    poster = photo_url(photo.id) if photo else catalogue_poster(product)
    about = shorten(f"Đồ án môn học. {translation.description}", 200, placeholder="…")
    name = escape(translation.name)
    address = "bikes" if product.kind == "bike" else "gear"
    tags = [
        f"<title>{name} | Tori</title>",
        f'<meta property="og:title" content="{name}" />',
        f'<meta property="og:description" content="{escape(about)}" />',
        f'<meta property="og:url" content="{origin}/{address}/{escape(product.slug)}" />',
    ]
    # The shop's own picture comes last, for a reader that cannot open the first.
    for image in filter(None, (poster, "/og.png")):
        tags.append(f'<meta property="og:image" content="{origin}{escape(image)}" />')
    # In a header, so that one answer gives Caddy both the status and the tags.
    encoded = b64encode("\n".join(tags).encode()).decode()
    return Response(status_code=204, headers={"X-Share": encoded})
