from sqlalchemy import ColumnElement, case, or_, select

from tori.models import Bike, Inventory, Product, Variant


def sellable_variant() -> ColumnElement[bool]:
    return (Product.lifecycle == "active") & Variant.archived.is_(False)


def on_show() -> ColumnElement[bool]:
    """A bike that is not published stays out of every answer to a visitor."""
    return or_(
        Product.bike_id.is_(None),
        Product.bike_id.in_(select(Bike.id).where(Bike.published)),
    )


def sellable_quantity() -> ColumnElement[int]:
    return case((sellable_variant(), Inventory.on_hand - Inventory.held), else_=0)
