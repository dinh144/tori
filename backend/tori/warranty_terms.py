"""Warranty terms, summarised from each brand's own page in data/warranties.json."""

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

from tori.models import Product, Variant

Words = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]


class Both(BaseModel):
    model_config = ConfigDict(extra="forbid")
    vi: Words
    en: Words


class Term(BaseModel):
    model_config = ConfigDict(extra="ignore")
    part: Both
    # Months, without any extension the owner has to register for.
    term: Annotated[int, Field(gt=0)] | Literal["lifetime"]
    # Whether the brand's page counts from the purchase or from the hand-over.
    starts: Literal["handover", "purchase"] = "handover"
    condition: Both
    # False when the page limits itself to another region or defers to a page we could not read.
    vietnam: bool
    source_url: str
    read_on: date


class Record(Term):
    model_config = ConfigDict(extra="forbid")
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


def product_terms(product: Product) -> list[Term]:
    return find_terms(
        product.provenance.get("brand"), product.kind, product.category, product.slug
    )


def variant_terms(db: Session, variant_ids: set[int]) -> dict[str, list[Term]]:
    return {
        sku: product_terms(product)
        for sku, product in db.execute(
            select(Variant.sku, Product)
            .join(Product, Product.id == Variant.product_id)
            .where(Variant.id.in_(variant_ids))
        )
    }
