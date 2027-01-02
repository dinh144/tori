"""Ride Bench: catalogue items placed on a catalogue bike, each with a fit verdict."""

from dataclasses import dataclass

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel
from sqlalchemy import select

from tori.catalogue import Language, availability, list_catalogue, quantity
from tori.db import Database
from tori.hardware_fit import Decision
from tori.models import Product, ProductTranslation, Variant
from tori.spec_fit import placeable, placement, specification_fit

router = APIRouter()


class BenchItem(BaseModel):
    slug: str
    sku: str | None
    name: str
    finish: str | None
    price_vnd: int | None
    poster_path: str | None
    # A mount drawn on the bike, or the zone of a part that is not drawn.
    place: str
    visible: bool
    fit: Decision


@dataclass(frozen=True)
class BenchCandidate:
    product: Product
    slug: str
    sku: str | None
    in_stock: bool
    name: str
    finish: str | None
    price_vnd: int | None
    weight_grams: int | None
    variant_sku: str | None
    poster_path: str | None
    place: str
    visible: bool
    fit: Decision


def load_bench(
    db: Database, slug: str, locale: Language = "vi"
) -> tuple[Product, str, list[BenchCandidate]]:
    found = db.execute(
        select(Product, ProductTranslation.name)
        .outerjoin(
            ProductTranslation,
            (ProductTranslation.product_id == Product.id)
            & (ProductTranslation.locale == locale),
        )
        .where(
            Product.slug == slug, Product.kind == "bike", Product.lifecycle == "active"
        )
    ).one_or_none()
    if found is None:
        raise HTTPException(404, "Bike not found")
    bike, translated_name = found
    bike_name = translated_name or bike.slug
    # One query: each page of the list adds up the stock of the whole shop again.
    cards = list_catalogue(db, locale, limit=2**31 - 1, categories=placeable)
    # By category: a list of every item of a full shop is slow to send.
    fitted = Product.category.in_(placeable) & (Product.kind != "bike")
    products = {
        product.slug: product for product in db.scalars(select(Product).where(fitted))
    }
    # One variant represents the item. Prefer a priced variant and sellable stock.
    variants: dict[int, tuple[str | None, int | None, int | None, str, str | None]] = {}
    for product_id, variant_sku, price, weight, finish, stocked in db.execute(
        select(
            Variant.product_id,
            Variant.sku,
            Variant.price_vnd,
            Variant.weight_grams,
            Variant.finish_name,
            quantity > 0,
        )
        .join(Product, Product.id == Variant.product_id)
        .outerjoin(availability, availability.c.variant_id == Variant.id)
        .where(fitted, Variant.archived.is_(False))
        # The last row wins: priced variants last, then stock, then the lowest SKU.
        .order_by(Variant.price_vnd.is_not(None), quantity > 0, Variant.sku.desc())
    ):
        # Weight is independent of whether the variant can be sold.
        variants[product_id] = (
            variant_sku if stocked and price is not None else None,
            price,
            weight,
            variant_sku,
            finish,
        )
    items: list[BenchCandidate] = []
    for card in cards:
        product = products.get(card.slug)
        placed = placement(product) if product else None
        if product is None or placed is None:
            continue
        place, interface, visible = placed
        sku, price, weight_grams, representative_sku, finish = variants.get(
            product.id, (None, None, None, None, None)
        )
        items.append(
            BenchCandidate(
                product=product,
                slug=card.slug,
                sku=sku,
                in_stock=card.available > 0,
                name=card.name,
                finish=finish,
                price_vnd=price,
                weight_grams=weight_grams,
                variant_sku=representative_sku,
                poster_path=card.poster_path,
                place=place,
                visible=visible,
                # Staff evidence is bound to stock lots, which the bench does not pick.
                fit=specification_fit(interface, bike, product),
            )
        )
    return bike, bike_name, items


@router.get("/bench/{slug}")
def bench(slug: str, db: Database, locale: Language = "vi") -> list[BenchItem]:
    _, _, candidates = load_bench(db, slug, locale)
    return [
        BenchItem(
            slug=item.slug,
            sku=item.sku,
            name=item.name,
            finish=item.finish,
            price_vnd=item.price_vnd,
            poster_path=item.poster_path,
            place=item.place,
            visible=item.visible,
            fit=item.fit,
        )
        for item in candidates
    ]
