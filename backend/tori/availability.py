from typing import Literal

from sqlalchemy import ColumnElement, Select, case, select

from tori.models import Inventory, Product, Variant

StoreCode = Literal["hcmc", "hanoi"]


def sellable_variant() -> ColumnElement[bool]:
    return (Product.lifecycle == "active") & Variant.archived.is_(False)


def sellable_quantity() -> ColumnElement[int]:
    return case((sellable_variant(), Inventory.on_hand - Inventory.held), else_=0)


def variants_in_stock() -> Select[int]:
    """Versions that some store can sell now, whatever put the goods there."""
    return (
        select(Inventory.variant_id)
        .join(Variant, Variant.id == Inventory.variant_id)
        .join(Product, Product.id == Variant.product_id)
        .where(sellable_variant(), Inventory.on_hand > Inventory.held)
    )
