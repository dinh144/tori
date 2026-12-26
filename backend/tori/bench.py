"""Ride Bench: catalogue items placed on a catalogue bike, each with a fit verdict."""

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel
from sqlalchemy import select

from tori.catalogue import Language, availability, list_catalogue, quantity
from tori.db import Database
from tori.hardware_fit import Decision
from tori.models import Product, Variant
from tori.spec_fit import placement, specification_fit

router = APIRouter()


class BenchItem(BaseModel):
    slug: str
    sku: str | None
    name: str
    price_vnd: int | None
    poster_path: str | None
    # A mount drawn on the bike, or the zone of a part that is not drawn.
    place: str
    visible: bool
    fit: Decision


@router.get("/bench/{slug}")
def bench(slug: str, db: Database, locale: Language = "vi") -> list[BenchItem]:
    bike = db.scalar(
        select(Product).where(
            Product.slug == slug, Product.kind == "bike", Product.lifecycle == "active"
        )
    )
    if bike is None:
        raise HTTPException(404, "Bike not found")
    # One query: each page of the list adds up the stock of the whole shop again.
    cards = list_catalogue(db, locale, limit=2**31 - 1)
    products = {
        product.slug: product
        for product in db.scalars(
            select(Product).where(
                Product.slug.in_([card.slug for card in cards if card.kind != "bike"])
            )
        )
    }
    # shortcut: one priced variant stands for the item, one with sellable stock when
    # there is one; pick a variant on the bench once an accessory sells in more than
    # one size or colour.
    priced: dict[int, tuple[str | None, int | None]] = {}
    for product_id, variant_sku, variant_price, stocked in db.execute(
        select(Variant.product_id, Variant.sku, Variant.price_vnd, quantity > 0)
        .outerjoin(availability, availability.c.variant_id == Variant.id)
        .where(
            Variant.product_id.in_([product.id for product in products.values()]),
            Variant.archived.is_(False),
            Variant.price_vnd.is_not(None),
        )
        # The last row wins: stocked variants last, then the lowest SKU.
        .order_by(quantity > 0, Variant.sku.desc())
    ):
        # Without stock the price still shows, but nothing can go in the cart.
        priced[product_id] = variant_sku if stocked else None, variant_price
    items = []
    for card in cards:
        product = products.get(card.slug)
        placed = placement(product) if product else None
        if product is None or placed is None:
            continue
        place, interface, visible = placed
        sku, price = priced.get(product.id, (None, None))
        items.append(
            BenchItem(
                slug=card.slug,
                sku=sku,
                name=card.name,
                price_vnd=price,
                poster_path=card.poster_path,
                place=place,
                visible=visible,
                # Staff evidence is bound to stock lots, which the bench does not pick.
                fit=specification_fit(interface, bike, product),
            )
        )
    return items
