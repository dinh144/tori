from typing import Literal

from sqlalchemy import ColumnElement, case

from tori.models import Inventory, Product, Variant

StoreCode = Literal["hcmc", "hanoi"]


def sellable_variant() -> ColumnElement[bool]:
    return (Product.lifecycle == "active") & Variant.archived.is_(False)


def sellable_quantity() -> ColumnElement[int]:
    return case((sellable_variant(), Inventory.on_hand - Inventory.held), else_=0)
