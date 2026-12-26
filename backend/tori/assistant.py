from datetime import date, datetime, timedelta
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, ConfigDict, Field, StrictBool
from sqlalchemy import func, or_, select

from tori.auth import require_origin, session_cookie, token_hash
from tori.catalogue import (
    Language,
    availability,
    catalogue_poster,
    photo_query,
    photo_url,
    quantity,
    variant_media_id,
    visible_variants,
)
from tori.checkout import (
    active_checkout,
    cart_full,
    conflict,
    locked_cart,
    max_line_quantity,
)
from tori.db import Database
from tori.models import (
    Appointment,
    Bike,
    CartLine,
    CartProposal,
    Checkout,
    Inventory,
    Order,
    OrderClaim,
    PickupSlot,
    Product,
    ProductMedia,
    ProductPhoto,
    ProductTranslation,
    Shipment,
    Variant,
)
from tori.order_access import customer
from tori.rates import database_time
from tori.support import require_bot_allowed

router = APIRouter(dependencies=[Depends(require_origin)])


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class Preferences(Input):
    locale: Language
    style: str = Field(min_length=1, max_length=100)
    size: str = Field(min_length=1, max_length=100)
    budget_vnd: int = Field(strict=True, gt=0, le=2**53 - 1)


class Advice(Preferences):
    intent: Literal["recommend"]
    thread_id: UUID | None = None


class ProposalRequest(Input):
    intent: Literal["propose"]
    sku: str = Field(min_length=1, max_length=128)
    quantity: int = Field(strict=True, gt=0, le=2147483647)
    thread_id: UUID | None = None


class StatusRequest(Input):
    intent: Literal["status"]
    order_id: UUID


class Confirmation(Input):
    confirmed: StrictBool


class Choice(BaseModel):
    sku: str
    name: str
    slug: str
    options: dict[str, str]
    unit_vnd: int
    poster_path: str | None


class Proposal(BaseModel):
    id: UUID
    sku: str
    options: dict[str, str]
    quantity: int
    previous_quantity: int
    unit_vnd: int
    expires_at: datetime


class Status(BaseModel):
    status: str
    eta: date | datetime | None


@router.post("/recommendations")
def recommendations(data: Preferences, db: Database) -> list[Choice]:
    photo = (
        photo_query(Product.id)
        .with_only_columns(ProductPhoto.id)
        .limit(1)
        .scalar_subquery()
    )
    rows = db.execute(
        select(
            Variant,
            Product,
            Bike.slug,
            ProductTranslation.name,
            ProductMedia.poster_path,
            photo,
        )
        .select_from(Variant)
        .join(Product, Product.id == Variant.product_id)
        .join(Bike, Bike.id == Product.bike_id)
        .join(ProductTranslation, ProductTranslation.product_id == Product.id)
        .join(availability, availability.c.variant_id == Variant.id)
        .outerjoin(ProductMedia, ProductMedia.id == variant_media_id)
        .where(
            Product.lifecycle == "active",
            Bike.published,
            visible_variants,
            quantity > 0,
            ProductTranslation.locale == data.locale,
            Product.category == data.style,
            Variant.size == data.size,
            Variant.price_vnd <= data.budget_vnd,
        )
        .order_by(Variant.price_vnd, Variant.sku)
    )
    return [
        Choice(
            sku=v.sku,
            slug=slug,
            name=name,
            unit_vnd=v.price_vnd,
            options=v.options,
            # Without a photo of this colour, the one that the shop's lists show.
            poster_path=poster
            or (photo_url(photo_id) if photo_id else catalogue_poster(product)),
        )
        for v, product, slug, name, poster, photo_id in rows
        if v.price_vnd is not None
    ]


class FakeAdapter:
    def advise(self, data: Advice, db: Database) -> list[Choice]:
        return recommendations(data, db)


def order_status(data: StatusRequest, request: Request, db: Database) -> Status:
    user = customer(request, db)
    state = db.scalar(
        select(Order.state)
        .outerjoin(OrderClaim)
        .where(
            Order.id == data.order_id,
            or_(Order.principal == user.id, OrderClaim.user_id == user.id),
        )
    )
    if state is None:
        raise HTTPException(404, detail={"code": "order_not_found"})
    pickup = db.scalar(
        select(PickupSlot.starts_at)
        .join(Appointment)
        .where(Appointment.order_id == data.order_id, Appointment.state == "booked")
    )
    delivery = db.scalar(
        select(func.max(Shipment.promised_on)).where(
            Shipment.order_id == data.order_id,
            Shipment.status.in_(["preparing", "shipped"]),
        )
    )
    return Status(status=state, eta=(pickup or delivery) if state == "kept" else None)


def available(db: Database, variant: Variant, amount: int) -> bool:
    product = db.get(Product, variant.product_id, with_for_update=True)
    if (
        not product
        or product.lifecycle != "active"
        or variant.archived
        or variant.price_vnd is None
    ):
        return False
    if variant.bike_id is not None:
        bike = db.get(Bike, variant.bike_id, with_for_update=True)
        if not bike or not bike.published:
            return False
    stock = db.scalars(
        select(Inventory)
        .where(Inventory.variant_id == variant.id)
        .order_by(Inventory.store_id, Inventory.lot)
        .with_for_update()
    )
    return (
        amount <= 2147483647 and sum(row.on_hand - row.held for row in stock) >= amount
    )


def binding(request: Request, checkout: Checkout) -> bytes:
    if checkout.user_id is not None:
        return token_hash(request.cookies[session_cookie])
    assert checkout.guest_id is not None
    return checkout.guest_id.bytes


def propose(
    data: ProposalRequest, request: Request, response: Response, db: Database
) -> Proposal:
    checkout = active_checkout(request, response, db)
    cart = locked_cart(db, checkout)
    variant = db.scalar(
        select(Variant).where(Variant.sku == data.sku).with_for_update()
    )
    if variant is None:
        raise HTTPException(404, detail={"code": "unknown_sku"})
    line = db.get(CartLine, (checkout.id, variant.id))
    if line is not None and line.bike_unit_id is not None:
        raise conflict("bike_item_quantity_fixed")
    before = line.quantity if line else 0
    if not available(db, variant, before + data.quantity):
        raise conflict("stock_unavailable")
    row = CartProposal(
        checkout_id=checkout.id,
        principal=checkout.user_id or checkout.guest_id,
        session_hash=binding(request, checkout),
        cart_revision=cart.revision,
        variant_id=variant.id,
        sku=variant.sku,
        options=variant.options,
        variant_revision=variant.revision,
        quantity=data.quantity,
        previous_quantity=before,
        unit_vnd=variant.price_vnd,
        expires_at=database_time(db) + timedelta(minutes=10),
    )
    db.add(row)
    db.flush()
    return Proposal.model_validate(row, from_attributes=True)


@router.post("/chat")
def chat(
    data: Annotated[
        Advice | ProposalRequest | StatusRequest, Field(discriminator="intent")
    ],
    request: Request,
    response: Response,
    db: Database,
) -> list[Choice] | Proposal | Status:
    with db.begin():
        if isinstance(data, StatusRequest):
            return order_status(data, request, db)
        if data.thread_id is not None:
            user = customer(request, db)
            require_bot_allowed(db, user.id, data.thread_id)
        if isinstance(data, Advice):
            return FakeAdapter().advise(data, db)
        return propose(data, request, response, db)


@router.post("/chat/proposals/{proposal_id}/confirm")
def confirm(
    proposal_id: UUID,
    data: Confirmation,
    request: Request,
    response: Response,
    db: Database,
) -> dict[str, int]:
    if not data.confirmed:
        raise HTTPException(422, detail={"code": "confirmation_required"})
    with db.begin():
        checkout = active_checkout(request, response, db, create=False)
        if checkout.guest_id is not None and session_cookie in request.cookies:
            raise HTTPException(404, detail={"code": "proposal_not_found"})
        cart = locked_cart(db, checkout)
        row = db.scalar(
            select(CartProposal)
            .where(
                CartProposal.id == proposal_id,
                CartProposal.checkout_id == checkout.id,
                CartProposal.principal == (checkout.user_id or checkout.guest_id),
                CartProposal.session_hash == binding(request, checkout),
            )
            .with_for_update()
        )
        if not row:
            raise HTTPException(404, detail={"code": "proposal_not_found"})
        if row.consumed:
            return {"revision": row.cart_revision + 1}
        variant = db.get(Variant, row.variant_id, with_for_update=True)
        line = db.get(CartLine, (checkout.id, row.variant_id))
        total = row.previous_quantity + row.quantity
        reason = None
        if (
            cart.revision != row.cart_revision
            or (line.quantity if line else 0) != row.previous_quantity
        ):
            reason = "cart_changed"
        elif (
            not variant
            or variant.sku != row.sku
            or variant.options != row.options
            or variant.revision != row.variant_revision
            or variant.price_vnd != row.unit_vnd
        ):
            reason = "variant_changed"
        elif line is not None and line.bike_unit_id is not None:
            reason = "bike_item_quantity_fixed"
        elif line is None and cart_full(db, checkout.id):
            reason = "cart_full"
        elif (
            row.quantity <= 0
            or total > max_line_quantity
            or not available(db, variant, total)
        ):
            reason = "stock_unavailable"
        elif database_time(db) >= row.expires_at:
            reason = "proposal_expired"
        if not reason:
            if line:
                line.quantity = total
            else:
                db.add(
                    CartLine(
                        checkout_id=checkout.id,
                        variant_id=row.variant_id,
                        quantity=total,
                    )
                )
            cart.revision += 1
            row.consumed = True
            return {"revision": cart.revision}
        # Persist invalidation even if the original price or stock later returns.
        row.expires_at = database_time(db)
    raise conflict(reason)
