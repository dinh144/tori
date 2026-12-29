"""Warranty terms from maker pages or the shop's pre-owned inspection record."""

import os
from datetime import date
from functools import cache
from pathlib import Path
from typing import Annotated, Literal

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    HttpUrl,
    StringConstraints,
    TypeAdapter,
)
from sqlalchemy import select
from sqlalchemy.orm import Session

from tori.models import PreOwnedBike, Product, Variant
from tori.rates import local_time
from tori.real_catalogue import brand_slug

Words = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]


class Both(BaseModel):
    model_config = ConfigDict(extra="forbid")
    vi: Words
    en: Words


class Term(BaseModel):
    model_config = ConfigDict(extra="ignore")
    part: Both
    # Months, without any extension the owner has to register for.
    term: Annotated[int, Field(ge=0)] | Literal["lifetime"]
    # Whether the brand's page counts from the purchase or from the hand-over.
    starts: Literal["handover", "purchase"] = "handover"
    condition: Both
    # False when the page limits itself to another region or defers to a page we could not read.
    vietnam: bool
    source_url: str
    read_on: date
    source_kind: Literal["shop"] | None = None


class Record(Term):
    model_config = ConfigDict(extra="forbid")
    term: Annotated[int, Field(gt=0)] | Literal["lifetime"]
    brand: Words
    # A product kind, "kind/category", or a slug.
    covers: Annotated[list[Words], Field(min_length=1)]


@cache
def records() -> list[Record]:
    path = Path(__file__).resolve().parents[1] / "data" / "warranties.json"
    rows = TypeAdapter(list[Record]).validate_json(path.read_bytes())
    for row in rows:
        HttpUrl(row.source_url)
    return rows


def find_terms(brand: object, kind: str, category: str, slug: str) -> list[Term]:
    names = {kind, f"{kind}/{category}", slug}
    return [
        Term.model_validate(row.model_dump())
        for row in records()
        if row.brand == brand and names & set(row.covers)
    ]


def maker(product: Product) -> str:
    """The brand in the source record; a product that staff added has only a brand code."""
    recorded = product.provenance.get("brand")
    code = product.brand_code
    if recorded or code is None:
        return str(recorded or "")
    # Staff may rename a brand or swap two names; its code, the slug of the name, never changes.
    return next((row.brand for row in records() if brand_slug(row.brand) == code), code)


def resolved_terms(product: Product, resale: PreOwnedBike | None) -> list[Term]:
    if resale is not None:
        shop_months = resale.warranty_months
        origin = os.environ.get("APP_ORIGIN", "http://localhost:5173").rstrip("/")
        return [
            Term(
                part=Both(vi="Bảo hành cửa hàng", en="Shop warranty"),
                term=shop_months,
                condition=Both(
                    vi="Thời hạn tính từ ngày nhận xe."
                    if shop_months
                    else "Xe không kèm bảo hành cửa hàng.",
                    en="The warranty starts when you receive the bike."
                    if shop_months
                    else "This bike is sold without a shop warranty.",
                ),
                vietnam=True,
                source_url=f"{origin}/bikes/{product.slug}",
                read_on=resale.inspected_at.astimezone(local_time).date(),
                source_kind="shop",
            )
        ]
    return find_terms(maker(product), product.kind, product.category, product.slug)


def product_terms(db: Session, product: Product) -> list[Term]:
    return resolved_terms(
        product,
        db.scalar(select(PreOwnedBike).where(PreOwnedBike.product_id == product.id)),
    )


def variant_terms(db: Session, variant_ids: set[int]) -> dict[str, list[Term]]:
    return {
        sku: resolved_terms(product, resale)
        for sku, product, resale in db.execute(
            select(Variant.sku, Product, PreOwnedBike)
            .join(Product, Product.id == Variant.product_id)
            .outerjoin(PreOwnedBike, PreOwnedBike.variant_id == Variant.id)
            .where(Variant.id.in_(variant_ids))
        )
    }
