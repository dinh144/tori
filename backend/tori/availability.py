from typing import Literal

from sqlalchemy import ColumnElement, Select, case, select

from tori.models import Inventory, Product, Variant

StoreCode = Literal["hcmc", "hanoi"]


def sellable_variant() -> ColumnElement[bool]:
    return (Product.lifecycle == "active") & Variant.archived.is_(False)


def priced_variant() -> ColumnElement[bool]:
    return sellable_variant() & Variant.price_vnd.is_not(None)


def sellable_quantity() -> ColumnElement[int]:
    return case((sellable_variant(), Inventory.on_hand - Inventory.held), else_=0)


def variants_in_stock() -> Select[int]:
    """Versions that can be bought now: on show, with a price and with goods in a store."""
    return (
        select(Inventory.variant_id)
        .join(Variant, Variant.id == Inventory.variant_id)
        .join(Product, Product.id == Variant.product_id)
        .where(priced_variant(), Inventory.on_hand > Inventory.held)
    )
