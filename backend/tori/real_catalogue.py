"""Import the dated real catalogue snapshot into the shop."""

import argparse
import csv
import re
from collections.abc import Iterator
from datetime import date
from decimal import Decimal
from itertools import product as combinations
from pathlib import Path
from typing import Annotated, Literal
from urllib.parse import urlsplit

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    HttpUrl,
    JsonValue,
    StringConstraints,
    TypeAdapter,
    field_validator,
    model_validator,
)
from sqlalchemy import Update, cast, func, literal, or_, select, update
from sqlalchemy.dialects.postgresql import JSONB, insert
from sqlalchemy.orm import Session

from tori.db import database_engine
from tori.models import (
    Bike,
    Brand,
    Inventory,
    Product,
    ProductCategory,
    ProductFinish,
    ProductTranslation,
    Store,
    Variant,
)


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


def brand_slug(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", name.strip().lower()).strip("-")


KINDS = {
    "bikes": "bike",
    "accessories": "accessory",
    "helmets": "helmet",
    "parts": "part",
    "tools": "tool",
    "wear": "wear",
    "electronics": "electronics",
}
BOX_NOTES_FILENAME = "box-notes-2026-12-29.json"


class Price(BaseModel):
    vnd: Annotated[int, Field(strict=True, gt=0, le=2**63 - 1)]


class Item(BaseModel):
    id: Annotated[str, StringConstraints(pattern=r"^[a-z0-9]+(?:-[a-z0-9]+)*$")]
    department: str
    brand: str
    name: str
    category: str
    description: dict[str, str]
    colors: list[str] | None
    sizes: list[str] | dict[str, JsonValue] | None
    specs: dict[str, JsonValue] | None
    price: Price | None
    official_logo: dict[str, JsonValue] | None
    missing: list[str]


class BoxNotes(BaseModel):
    box_contents: MakerNote
    assembly: MakerNote


def read_box_notes(path: Path) -> dict[str, BoxNotes]:
    return TypeAdapter(dict[str, BoxNotes]).validate_json(path.read_bytes())


def box_note_updates(notes: dict[str, BoxNotes]) -> Iterator[Update]:
    for slug, pair in sorted(notes.items()):
        yield (
            update(Product)
            .where(
                Product.slug == slug,
                Product.kind == "bike",
                or_(Product.box_contents.is_(None), Product.assembly.is_(None)),
            )
            .values(
                box_contents=func.coalesce(
                    Product.box_contents,
                    cast(literal(pair.box_contents.model_dump_json()), JSONB),
                ),
                assembly=func.coalesce(
                    Product.assembly,
                    cast(literal(pair.assembly.model_dump_json()), JSONB),
                ),
                revision=Product.revision + 1,
            )
        )


def fill_box_notes(db: Session, notes: dict[str, BoxNotes]) -> None:
    for statement in box_note_updates(notes):
        db.execute(statement)


# "From 11.3 kg" is the lightest build, not the weight of the bike on sale.
weight_limit = re.compile(r"\b(from|starting|up to|ab|bis|từ|đến)\b", re.IGNORECASE)


class VariantWeightSource(BaseModel):
    # "model_figure" is the maker's one figure for the model: good enough to ship by,
    # never the exact weight of this size.
    status: Literal["exact", "model_figure"] = "exact"
    variant_size: str
    finish: str
    source_grams: Annotated[int, Field(gt=0, le=2**63 - 1)]
    applicable_size: str
    url: Annotated[str, StringConstraints(pattern=r"^https?://[^/\s]+")]
    access_date: date
    quoted_figure: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1)
    ]
    source_level: Literal["maker", "maker_archive", "dealer", "measured_review"]
    weight_basis: Literal["bare", "shipping"]


def read_variant_weights(path: Path) -> dict[str, VariantWeightSource]:
    weights: dict[str, VariantWeightSource] = {}
    with path.open(newline="", encoding="utf-8") as handle:
        rows = csv.DictReader(handle)
        required = {"sku", *VariantWeightSource.model_fields}
        if not required.issubset(rows.fieldnames or ()):
            raise ValueError("Weight evidence CSV is missing required columns")
        for row in rows:
            if row["status"] not in ("exact", "model_figure"):
                continue
            source = VariantWeightSource.model_validate(row)
            sku = row["sku"]
            if not sku or sku in weights:
                raise ValueError(f"Missing or duplicate weight evidence SKU: {sku}")
            if source.status == "exact":
                usable = source.applicable_size == source.variant_size
            else:
                usable = source.source_level in (
                    "maker",
                    "maker_archive",
                ) and not weight_limit.search(source.quoted_figure)
            if not usable or not urlsplit(source.url).hostname:
                raise ValueError(f"Invalid {source.status} weight source for {sku}")
            weights[sku] = source
    return weights


def sourced_weight_grams(item: Item, record: dict[str, JsonValue]) -> int | None:
    # An exact product-level mass applies to the single, unoptioned add-on.
    if item.department == "bikes" or isinstance(item.sizes, list) or item.colors:
        return None
    sources = record.get("sources")
    weight = record.get("weight")
    if "weight" in item.missing or not isinstance(sources, dict):
        return None
    source = sources.get("weight")
    if not isinstance(source, dict) or source != sources.get("identity"):
        return None
    url, accessed = source.get("url"), source.get("accessed_on")
    if not isinstance(url, str) or not url.startswith(("https://", "http://")):
        return None
    if not isinstance(accessed, str):
        return None
    try:
        date.fromisoformat(accessed)
    except ValueError:
        return None
    if not isinstance(weight, dict) or len(weight) != 1:
        return None
    unit, amount = next(iter(weight.items()))
    if unit not in {"g", "kg"} or type(amount) not in (int, float):
        return None
    grams = Decimal(str(amount)) * (1000 if unit == "kg" else 1)
    if not grams.is_finite() or not 0 < grams <= 2**63 - 1:
        return None
    return int(grams) if grams == grams.to_integral_value() else None


def seed_real_catalogue(
    db: Session, snapshot: Path, weights_csv: Path | None = None
) -> int:
    records = TypeAdapter(list[dict[str, JsonValue]]).validate_json(
        snapshot.read_bytes()
    )
    notes_path = snapshot.with_name(BOX_NOTES_FILENAME)
    notes = read_box_notes(notes_path) if notes_path.exists() else {}
    bike_slugs = {
        slug
        for row in records
        if row.get("department") == "bikes" and isinstance(slug := row.get("id"), str)
    }
    unknown = notes.keys() - bike_slugs
    if unknown:
        raise ValueError(f"Box notes refer to unknown bike slugs: {sorted(unknown)}")
    stores = db.scalars(select(Store.id).where(Store.code.in_(["hcmc", "hanoi"]))).all()
    if len(stores) != 2:
        raise RuntimeError("Apply the store migration before importing the catalogue")
    weights = read_variant_weights(weights_csv) if weights_csv is not None else {}
    snapshots: dict[str, dict[str, JsonValue]] = {}
    legacy_weights: dict[str, tuple[int, int]] = {}
    added = 0
    for record in records:
        item = Item.model_validate(record)
        snapshots[item.id] = record
        kind = KINDS[item.department]
        grams = sourced_weight_grams(item, record)
        sku_prefix = f"TORI-{item.id.upper()}"
        # Serialize the importer on the product identity, including items without Bike rows.
        existing = db.scalar(select(Product).where(Product.slug == item.id))
        if existing is not None:
            # The record and its specs belong to the snapshot: shops seeded earlier
            # keep old photos and fixed mistakes, and the weight check needs them fresh.
            sources = existing.provenance.get("variant_weight_sources")
            existing.provenance = (
                record
                if sources is None
                else {**record, "variant_weight_sources": sources}
            )
            existing.specs = item.specs or {}
            if isinstance(item.sizes, list) and existing.bike_id is None:
                restore_cut_sizes(db, existing.id, item.sizes)
            if (
                grams is not None
                and existing.kind == kind
                and {
                    key: value
                    for key, value in existing.provenance.items()
                    if key != "variant_weight_sources"
                }
                == record
            ):
                legacy_weights[f"{sku_prefix}-1"] = (existing.id, grams)
            continue
        bike_id = None
        specs = item.specs or {}
        if kind == "bike":
            bike_id = db.scalar(
                insert(Bike)
                .values(
                    slug=item.id, category=item.category, published=True, specs=specs
                )
                .on_conflict_do_nothing(index_elements=[Bike.slug])
                .returning(Bike.id)
            )
            if bike_id is None:
                continue
        db.execute(
            insert(ProductCategory)
            .values(code=item.category, name_vi=item.category, name_en=item.category)
            .on_conflict_do_nothing()
        )
        category = db.get(ProductCategory, item.category, with_for_update=True)
        if category is None or category.retired:
            raise RuntimeError(f"Cannot import into retired category: {item.category}")
        brand_name = item.brand.strip()
        brand_code: str | None = None
        if code := brand_slug(brand_name):
            db.execute(
                insert(Brand)
                .values(code=code, name=brand_name)
                .on_conflict_do_nothing()
            )
            brand_code = db.scalar(
                select(Brand.code).where(
                    or_(
                        Brand.code == code,
                        func.lower(Brand.name) == brand_name.lower(),
                    )
                )
            )
        pair = notes.get(item.id)
        product_id = db.scalar(
            insert(Product)
            .values(
                slug=item.id,
                bike_id=bike_id,
                kind=kind,
                category=item.category,
                brand_code=brand_code,
                specs=specs,
                lifecycle="active",
                provenance=record,
                **(pair.model_dump(mode="json") if pair is not None else {}),
            )
            .on_conflict_do_nothing(index_elements=[Product.slug])
            .returning(Product.id)
        )
        if product_id is None:
            if bike_id is not None:
                raise RuntimeError(f"Conflicting product identity: {item.id}")
            continue
        for locale in ("vi", "en"):
            db.add(
                ProductTranslation(
                    product_id=product_id,
                    locale=locale,
                    name=f"{item.brand} {item.name}"
                    if not item.name.startswith(f"{item.brand} ")
                    else item.name,
                    description=item.description[locale],
                )
            )
        sizes = list(dict.fromkeys(item.sizes)) if isinstance(item.sizes, list) else []
        colors = list(dict.fromkeys(item.colors or []))
        db.add_all(
            ProductFinish(product_id=product_id, name=finish)
            for finish in colors or ([""] if bike_id is not None else [])
        )
        db.flush()
        # The shop's configurations and stock are sample data. Source option lists
        # and any supplier SKUs are kept separately in the original record.
        for number, (size, finish) in enumerate(
            combinations(sizes or [""], colors or [""]), 1
        ):
            options = {
                key: value
                for key, value in (("size", size), ("finish", finish))
                if value or bike_id is not None
            }
            variant = Variant(
                product_id=product_id,
                bike_id=bike_id,
                sku=f"{sku_prefix}-{number}",
                size=size if bike_id is not None else None,
                finish=finish if bike_id is not None else None,
                options=options,
                price_vnd=item.price.vnd if item.price is not None else None,
                weight_grams=grams,
            )
            db.add(variant)
            db.flush()
            db.add_all(
                Inventory(store_id=store, variant_id=variant.id, on_hand=2)
                for store in stores
            )
        added += 1
    if weights or legacy_weights:
        backfill_variant_weights(db, snapshots, weights, legacy_weights)
    fill_box_notes(db, notes)
    return added


def restore_cut_sizes(db: Session, product_id: int, sizes: list[str]) -> None:
    """An older snapshot cut some sizes inside their brackets: "UY (50"."""
    for variant in db.scalars(
        select(Variant)
        .where(Variant.product_id == product_id)
        .order_by(Variant.id)
        .with_for_update()
    ):
        size = variant.options.get("size", "")
        whole = [name for name in sizes if name.startswith(size)]
        if size.count("(") > size.count(")") and len(whole) == 1:
            variant.options = {**variant.options, "size": whole[0]}


def backfill_variant_weights(
    db: Session,
    snapshots: dict[str, dict[str, JsonValue]],
    weights: dict[str, VariantWeightSource],
    legacy_weights: dict[str, tuple[int, int]],
) -> None:
    # Checkout also locks variants before products, each in ID order.
    variants = {
        variant.sku: variant
        for variant in db.scalars(
            select(Variant)
            .where(Variant.sku.in_(weights.keys() | legacy_weights.keys()))
            .order_by(Variant.id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
    }
    missing = weights.keys() - variants.keys()
    if missing:
        raise ValueError(
            f"Weight evidence SKUs are absent from the catalogue: {sorted(missing)}"
        )
    products = {
        product.id: product
        for product in db.scalars(
            select(Product)
            .where(Product.id.in_({variants[sku].product_id for sku in weights}))
            .order_by(Product.id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
    }
    for sku, (product_id, grams) in legacy_weights.items():
        variant = variants.get(sku)
        if (
            variant is not None
            and variant.product_id == product_id
            and not variant.options
            and variant.weight_grams is None
        ):
            variant.weight_grams = grams
    for sku, source in weights.items():
        variant = variants[sku]
        product = products[variant.product_id]
        provenance = dict(product.provenance)
        sources = provenance.pop("variant_weight_sources", {})
        if provenance != snapshots.get(product.slug) or not isinstance(sources, dict):
            raise ValueError(f"Weight evidence catalogue snapshot differs for {sku}")
        options = {
            key: value
            for key, value in (("size", source.variant_size), ("finish", source.finish))
            if value or product.kind == "bike"
        }
        if variant.options != options:
            raise ValueError(f"Weight evidence options differ for {sku}")
        if variant.weight_grams is None:
            variant.weight_grams = source.source_grams
            product.provenance = {
                **provenance,
                "variant_weight_sources": {
                    **sources,
                    sku: source.model_dump(mode="json"),
                },
            }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("snapshot", type=Path)
    parser.add_argument("--weights", type=Path, help="Verified variant evidence CSV")
    args = parser.parse_args()
    with Session(database_engine()) as session, session.begin():
        count = seed_real_catalogue(session, args.snapshot, args.weights)
    print(f"Added {count} real products.")
