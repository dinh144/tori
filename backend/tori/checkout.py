import os
import re
import secrets
import unicodedata
from collections import Counter
from collections.abc import Iterable
from datetime import date, datetime, timedelta
from typing import Annotated, Literal, get_args
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException, Path, Request, Response
from pydantic import BaseModel, Field, PrivateAttr, field_validator, model_validator
from sqlalchemy import ColumnElement, Select, and_, func, or_, select
from sqlalchemy.orm import Session, aliased

from tori.auth import (
    note_use,
    require_origin,
    session_cookie,
    session_lifetime,
    token_hash,
)
from tori.availability import priced_variant, sellable_quantity
from tori.bank_transfer import bank_account
from tori.catalogue import RateView
from tori.db import Database
from tori.delivery_estimate import StoreEstimate, estimate
from tori.discounts import (
    AppliedCode,
    DiscountTerms,
    allocate_discount,
    charge_maximum,
    check_charge,
    deposit_for,
    discount_total,
    load_discounts,
    normalize_code,
)
from tori.hardware_fit import FitPair, fit_pairs
from tori.models import (
    Cart,
    CartLine,
    CartService,
    Checkout,
    DeliveryCoverage,
    DeliveryLocality,
    DiscountPolicy,
    ExchangeRate,
    GuestSession,
    Inventory,
    Order,
    OrderLine,
    OrderUnit,
    Payment,
    PickupSlot,
    Product,
    ProductTranslation,
    Quote,
    RewardRule,
    Service,
    ShippingWeightBand,
    Store,
    User,
    Variant,
    unverified_lot,
)
from tori.models import Session as LoginSession
from tori.point_offers import CustomerOffer, fitting_offer
from tori.rates import charge_minor, charge_rate, database_time, latest_rate, local_time
from tori.rewards import active_rule, balance, earned_points, reward_value
from tori.trade_in_credit import usable_trade_in
from tori.workshop import (
    CartServiceView,
    FittedReturnTerms,
    ServiceOffer,
    ServiceSelection,
    day_key,
    earliest_pickup,
    fits,
    load_days,
    no_show_fee,
    on_grid,
    services_by_code,
    slot_available,
)

router = APIRouter()
guest_cookie = "__Host-tori-guest"
max_line_quantity = 10
max_cart_lines = 10
max_open_orders = 3
max_open_units = 2
unwritten_cart = UUID(int=0)
CashMethod = Literal["cash_pickup", "cash_delivery"]
# None stands for a card.
ChosenMethod = CashMethod | Literal["bank_transfer"]
PaymentMethod = Literal[
    "card", "no_charge", "cash_pickup", "cash_delivery", "bank_transfer"
]


class PaymentMethods(BaseModel):
    card: bool
    cash_methods: list[CashMethod]
    cash_sign_in_required: bool
    bank_transfer: bool


def pays_cash(method: str | None) -> bool:
    return method in get_args(CashMethod)


# From the capture of the deposit; then the order closes and the deposit goes back.
deposit_hold = timedelta(days=7)


def cash_enabled() -> bool:
    return os.environ.get("TORI_CASH_ENABLED") == "1"


@router.get("/checkout/payment-methods")
def payment_methods(
    request: Request, response: Response, db: Database
) -> PaymentMethods:
    response.headers["Cache-Control"] = "no-store"
    with db.begin():
        try:
            user = lock_login_user(request, db)
        except HTTPException:
            user = None
    return PaymentMethods(
        card=bool(os.environ.get("STRIPE_SECRET_KEY")),
        cash_methods=["cash_pickup", "cash_delivery"] if cash_enabled() else [],
        cash_sign_in_required=user is None or user.role != "customer",
        bank_transfer=bank_account() is not None,
    )


class StoreStock(BaseModel):
    store_id: int
    available: int
    revision: int
    _lots: dict[str, int] = PrivateAttr(default_factory=dict)


class CartItem(BaseModel):
    bike_unit_id: UUID | None = None
    sku: str
    product_slug: str | None = None
    name_vi: str | None = None
    name_en: str | None = None
    size: str | None
    finish: str | None
    options: dict[str, str]
    quantity: int
    unit_vnd: int | None
    unit_usd_minor: int | None = None
    variant_revision: int
    variant_id: int = 0
    weight_grams: int | None = None
    includes_bike: bool = True
    stock: list[StoreStock]
    _product_kind: str = PrivateAttr(default="")


class CartView(BaseModel):
    checkout_id: UUID
    pending_order_id: UUID | None = None
    revision: int
    server_time: datetime
    usd_rate: RateView | None = None
    card_limit_vnd: int = charge_maximum
    lines: list[CartItem]
    services: list[CartServiceView] = Field(default_factory=list)


class CartRevision(BaseModel):
    revision: int = Field(gt=0)


class CartVersion(CartRevision):
    checkout_id: UUID


class CartEdit(CartVersion):
    quantity: int = Field(gt=0, le=max_line_quantity)


class QuoteRequest(CartRevision):
    checkout_id: UUID
    locale: Literal["vi", "en"]
    payment_method: ChosenMethod | None = None
    pickup_store_id: int | None = Field(default=None, gt=0, le=2_147_483_647)
    pickup_slot_id: int | None = Field(default=None, gt=0, le=2_147_483_647)
    delivery_locality: str | None = Field(default=None, min_length=1, max_length=128)
    delivery_address: str | None = Field(default=None, min_length=1, max_length=500)
    reward_points: int = Field(default=0, strict=True, ge=0, le=2_147_483_647)
    trade_in_id: UUID | None = None

    discount_codes: list[Annotated[str, Field(max_length=80)]] = Field(
        default_factory=list, max_length=3
    )

    @field_validator("discount_codes")
    @classmethod
    def valid_codes(cls, values: list[str]) -> list[str]:
        normalized = [normalize_code(value) for value in values]
        if len(normalized) != len(set(normalized)):
            raise ValueError("Duplicate discount codes")
        return sorted(normalized)

    @model_validator(mode="after")
    def destination(self) -> "QuoteRequest":
        if self.pickup_store_id is not None:
            if self.delivery_locality is None and self.delivery_address is None:
                return self
        elif (
            (
                self.delivery_locality
                and self.delivery_address
                and self.pickup_slot_id is None
            )
            or self.delivery_locality is None
            and self.delivery_address is None
            and self.pickup_slot_id is None
        ):
            return self
        raise ValueError("Choose a pickup store or a delivery locality and address")


class Allocation(BaseModel):
    sku: str
    store_id: int
    quantity: int
    unit_minor: int
    variant_id: int | None = None
    unit_discount_minor: int = 0
    extra_discount_units: int = 0
    _lots: dict[str, int] = PrivateAttr(default_factory=dict)

    def lot_quantities(self) -> dict[str, int]:
        return self._lots or {unverified_lot: self.quantity}


class DeliveryRoute(BaseModel):
    store_id: int
    fee_vnd: int
    promised_on: date
    coverage_revision: int


class WeightBandView(BaseModel):
    max_weight_grams: int
    fee_vnd: int
    revision: int


class CheckoutOffer(BaseModel):
    checkout_id: UUID
    cart_revision: int
    server_time: datetime
    currency: Literal["VND", "USD"]
    rate_id: int | None
    rate_stale: bool
    pickup_store_id: int | None
    pickup_slot_id: int | None = None
    delivery_routes: list[DeliveryRoute] = Field(default_factory=list)
    fee_minor: int = 0
    shipping_weight_grams: int | None = None
    weight_band: WeightBandView | None = None
    discount_policy_revision: int | None = None
    discount_minor: int = 0
    discounts: list[AppliedCode] = Field(default_factory=list)
    reward_rule_version: int | None = None
    reward_points: int = 0
    reward_vnd: int = 0
    reward_minor: int = 0
    reward_earn_points: int = 0
    trade_in_id: UUID | None = None
    trade_in_minor: int = 0
    # Above the limit of one charge: paid online now, the rest at the store.
    deposit_minor: int = 0
    transfer_days: tuple[int, int] | None
    allocations: list[Allocation]
    total_minor: int
    payment_method: PaymentMethod | None = None
    services: list[ServiceOffer] = Field(default_factory=list)
    discount_applies_to: Literal["goods"] = "goods"
    fulfilment: Literal["pickup", "delivery", "service"] | None = None


class QuoteView(CheckoutOffer):
    quote_id: UUID
    expires_at: datetime
    # What the customer was shown. Later deliveries change it, never the quote.
    delivery_estimates: list[StoreEstimate] = Field(default_factory=list)
    # Extra points this order takes; placing it fails when the offer is gone.
    point_offer: CustomerOffer | None = None


class PreviewView(CheckoutOffer):
    first_pickup_slot_id: int | None = None
    pickup_earliest_at: datetime | None = None


Sku = Annotated[str, Path(min_length=1, max_length=128)]


def conflict(code: str, **recovery: int | str) -> HTTPException:
    return HTTPException(409, detail={"code": code, **recovery})


def lock_login_user(
    request: Request, db: Database, *, lock: bool = True
) -> User | None:
    """The signed-in user. Without the lock it only reads: no wait, no time of use."""
    token = request.cookies.get(session_cookie)
    if not token:
        return None
    found = (
        select(User)
        .join(LoginSession, User.id == LoginSession.user_id)
        .where(
            LoginSession.token_hash == token_hash(token),
            LoginSession.expires_at > func.clock_timestamp(),
            LoginSession.role == User.role,
            User.active,
        )
    )
    user = db.scalar(found.with_for_update(of=User) if lock else found)
    if user is None:
        raise HTTPException(401, detail={"code": "session_required"})
    if lock:
        # The join may have seen a session that was revoked while we waited for User.
        if db.scalar(found.with_only_columns(LoginSession.id)) is None:
            raise HTTPException(401, detail={"code": "session_required"})
        note_use(db, token)
    return user


def require_cash_customer(request: Request, db: Database) -> UUID:
    user = lock_login_user(request, db)
    if user is None or user.role != "customer":
        raise HTTPException(401, detail={"code": "cash_sign_in_required"})
    if user.email_verified_at is None:
        raise HTTPException(403, detail={"code": "cash_email_unverified"})
    return user.id


def cash_phone(value: str) -> str | None:
    """The one form of one phone number, or none when the text is anything else.

    0901..., +84 901... and 0084901... agree. A number from abroad starts with + or 00.
    """
    number = ""
    for char in value:
        if char.isdecimal():
            number += str(int(char))
        elif char == "+":
            number += char
        # Dashes of any kind, and the invisible marks that phones copy with a number.
        elif not (
            char.isspace()
            or char in "()."
            or unicodedata.category(char) in ("Pd", "Cf")
        ):
            return None
    found = re.fullmatch(
        r"(?:(?:\+|00)?84)?0?(2\d{9}|[35789]\d{8})", number
    ) or re.fullmatch(r"(?:\+|00)((?!84)[1-9]\d{7,14})", number)
    return found and found[1]


def limit_open_orders(
    db: Database,
    owner: UUID,
    cart: Cart,
    phone: str | None = None,
    *,
    deposit: bool = False,
    guest: bool = False,
) -> None:
    """Refuse a fourth open order that is not paid in full, or a third unit of one item.

    Cash and deposit orders count together, a deposit order also before its deposit is
    paid. A new visit makes a new guest, so the units of a guest count per phone too.
    The caller holds the lock of the account or guest.
    """
    kind = "deposit" if deposit else "cash"
    open_orders = (
        select(Order)
        .join(Payment)
        .where(
            # Another order from this cart waits for the first: that has its own answer.
            Order.checkout_id != cart.checkout_id,
            or_(
                Payment.state.in_(("cash_due", "deposit_paid")),
                and_(
                    Payment.method == "card",
                    Payment.expected_minor != Order.total_minor,
                    Order.state.in_(("pending", "checking")),
                ),
            ),
        )
    )

    def limit_units(orders: Select[UUID]) -> None:
        held = (
            select(func.count(OrderUnit.id))
            .join(OrderLine)
            .where(
                OrderLine.order_id.in_(orders),
                OrderLine.variant_id == CartLine.variant_id,
            )
            .scalar_subquery()
        )
        if db.scalars(
            select(CartLine.variant_id)
            .where(
                CartLine.checkout_id == cart.checkout_id,
                CartLine.quantity + held > max_open_units,
            )
            .limit(1)
        ).first():
            raise conflict(f"{kind}_item_limit")

    mine = open_orders.where(Order.principal == owner)
    if db.scalars(mine.with_only_columns(func.count())).one() >= max_open_orders:
        raise conflict(f"{kind}_order_limit")
    limit_units(mine.with_only_columns(Order.id))
    if phone is None:
        return
    number = cash_phone(phone)
    if number is None:
        raise HTTPException(
            422,
            detail=[
                {
                    "type": "value_error",
                    "loc": ["body", "phone"],
                    "msg": "Enter one phone number",
                }
            ],
        )
    # Held to the end: orders of others with this number wait and then see ours.
    db.execute(select(func.pg_advisory_xact_lock(15026, func.hashtext(number))))
    # shortcut: reads every open order, add a column when there are thousands.
    phones = db.execute(
        open_orders.with_only_columns(
            Order.id, Order.snapshot["contact"]["phone"].astext
        )
    )
    same_phone = [row for row, typed in phones if cash_phone(typed or "") == number]
    if len(same_phone) >= max_open_orders:
        raise conflict(f"{kind}_phone_limit")
    if guest:
        limit_units(select(Order.id).where(Order.id.in_(same_phone)))


def lock_guest(
    request: Request, db: Database, *, lock: bool = True
) -> GuestSession | None:
    guest_token = request.cookies.get(guest_cookie)
    if not guest_token:
        return None
    found = select(GuestSession).where(
        GuestSession.token_hash == token_hash(guest_token),
        GuestSession.expires_at > func.clock_timestamp(),
    )
    return db.scalar(found.with_for_update() if lock else found)


def set_guest_cookie(response: Response, token: str, lifetime: timedelta) -> None:
    response.set_cookie(
        guest_cookie,
        token,
        max_age=int(lifetime.total_seconds()),
        secure=True,
        httponly=True,
        samesite="lax",
    )


def issue_guest(
    response: Response, db: Database, *, request: Request | None = None
) -> GuestSession:
    guest_token = secrets.token_urlsafe(32)
    guest = GuestSession(
        token_hash=token_hash(guest_token),
        expires_at=database_time(db) + session_lifetime,
    )
    db.add(guest)
    db.flush()
    set_guest_cookie(response, guest_token, session_lifetime)
    if request is not None:
        request.cookies[guest_cookie] = guest_token
    return guest


def active_checkout(
    request: Request,
    response: Response,
    db: Database,
    *,
    create: bool = True,
    start: bool = True,
    pay_checkout_id: UUID | None = None,
) -> Checkout:
    response.headers["Cache-Control"] = "no-store"
    user = lock_login_user(request, db)
    if user is not None and user.role != "customer":
        raise HTTPException(401, detail={"code": "customer_session_required"})
    guest = lock_guest(request, db)

    if user is None and guest is None:
        if not create or not start:
            raise HTTPException(404, detail={"code": "checkout_not_found"})
        guest = issue_guest(response, db)

    predicates: list[ColumnElement[bool]] = []
    if user is not None:
        predicates.append(Checkout.user_id == user.id)
    if guest is not None:
        predicates.append(Checkout.guest_id == guest.id)
    candidates = (
        Checkout.is_current
        if pay_checkout_id is None
        else or_(Checkout.is_current, Checkout.id == pay_checkout_id)
    )
    checkouts = list(
        db.scalars(
            select(Checkout)
            .where(candidates, or_(*predicates))
            .order_by(Checkout.id)
            .with_for_update()
        )
    )
    blocking: dict[UUID, str] = {}
    if checkouts:
        for checkout_id, state in db.execute(
            select(Order.checkout_id, Order.state).where(
                Order.checkout_id.in_([row.id for row in checkouts]),
                Order.state.in_(("kept", "pending", "checking")),
            )
        ):
            blocking[checkout_id] = state
    if pay_checkout_id is not None and pay_checkout_id in blocking:
        return next(row for row in checkouts if row.id == pay_checkout_id)

    current = []
    for row in checkouts:
        if blocking.get(row.id) == "kept":
            if create:
                row.is_current = False
        elif row.is_current:
            current.append(row)
    guest_checkout = next((row for row in current if row.guest_id is not None), None)
    member_checkout = next((row for row in current if row.user_id is not None), None)

    if user is not None and guest_checkout is not None:
        if member_checkout is not None:
            if member_checkout.id in blocking:
                return member_checkout
            if guest_checkout.id not in blocking and not db.scalar(
                select(
                    or_(
                        select(CartLine.checkout_id)
                        .where(CartLine.checkout_id == guest_checkout.id)
                        .exists(),
                        select(CartService.checkout_id)
                        .where(CartService.checkout_id == guest_checkout.id)
                        .exists(),
                    )
                )
            ):
                return member_checkout
        if not create:
            return guest_checkout
        if member_checkout is not None:
            member_checkout.is_current = False
        db.flush()
        guest_checkout.user_id = user.id
        guest_checkout.guest_id = None
        return guest_checkout

    checkout = member_checkout or guest_checkout
    if checkout is not None:
        return checkout

    if not create or not start:
        raise HTTPException(404, detail={"code": "checkout_not_found"})
    db.flush()
    checkout = Checkout(
        user_id=user.id if user is not None else None,
        guest_id=guest.id if user is None and guest is not None else None,
    )
    db.add(checkout)
    db.flush()
    db.add(Cart(checkout_id=checkout.id))
    db.flush()
    return checkout


def locked_cart(db: Database, checkout: Checkout) -> Cart:
    cart = db.get(Cart, checkout.id, with_for_update=True)
    assert cart is not None
    return cart


def check_revision(cart: Cart, expected: int) -> None:
    if cart.revision != expected:
        raise conflict("cart_changed", revision=cart.revision)


def locked_edit_cart(
    db: Database, request: Request, response: Response, expected: CartVersion
) -> Cart:
    cart = locked_cart(db, active_checkout(request, response, db))
    # Whoever edits the unwritten cart gets a new one, which also starts at revision 1.
    if expected.checkout_id not in (cart.checkout_id, unwritten_cart):
        raise conflict("cart_changed", revision=cart.revision)
    check_revision(cart, expected.revision)
    return cart


def cart_view(
    db: Database,
    cart: Cart,
    *,
    locked_stock: dict[tuple[int, int, str], Inventory] | None = None,
) -> CartView:
    translation_vi = aliased(ProductTranslation)
    translation_en = aliased(ProductTranslation)
    rows = db.execute(
        select(
            CartLine,
            Variant,
            Product,
            Inventory,
            sellable_quantity(),
            translation_vi.name,
            translation_en.name,
        )
        .join(Variant, CartLine.variant_id == Variant.id)
        .join(Product, Variant.product_id == Product.id)
        .outerjoin(
            translation_vi,
            (translation_vi.product_id == Product.id) & (translation_vi.locale == "vi"),
        )
        .outerjoin(
            translation_en,
            (translation_en.product_id == Product.id) & (translation_en.locale == "en"),
        )
        .outerjoin(Inventory, Inventory.variant_id == Variant.id)
        .where(CartLine.checkout_id == cart.checkout_id)
        .order_by(Variant.sku, Inventory.store_id, Inventory.lot)
    ).all()
    now = database_time(db)
    rate = latest_rate(db, now.astimezone(local_time).date())
    items = goods_view(
        (
            (line.quantity, variant, product, stock, available, name_vi, name_en)
            for line, variant, product, stock, available, name_vi, name_en in rows
        ),
        rate=rate,
        locked_stock=locked_stock,
    )
    targets = {line.variant_id: line.bike_unit_id for line, *_ in rows}
    for item in items:
        item.bike_unit_id = targets[item.variant_id]
    return CartView(
        checkout_id=cart.checkout_id,
        revision=cart.revision,
        server_time=now,
        usd_rate=RateView.model_validate(rate) if rate else None,
        lines=items,
        services=[
            CartServiceView(
                id=line.id,
                service=line.service_code,
                store_id=line.store_id,
                starts_at=line.starts_at,
                goods_skus=line.goods_skus,
                fit_pin=line.fit_pin,
            )
            for line in db.scalars(
                select(CartService)
                .where(CartService.checkout_id == cart.checkout_id)
                .order_by(CartService.id)
            )
        ],
    )


def goods_view(
    rows: Iterable[
        tuple[int, Variant, Product, Inventory | None, int, str | None, str | None]
    ],
    *,
    rate: ExchangeRate | None = None,
    locked_stock: dict[tuple[int, int, str], Inventory] | None = None,
) -> list[CartItem]:
    items: dict[str, CartItem] = {}
    for quantity, variant, product, stock, available, name_vi, name_en in rows:
        if variant.sku not in items:
            items[variant.sku] = CartItem(
                sku=variant.sku,
                product_slug=product.slug,
                name_vi=name_vi,
                name_en=name_en,
                size=variant.size,
                finish=variant.finish,
                options=variant.options,
                quantity=quantity,
                unit_vnd=variant.price_vnd,
                unit_usd_minor=charge_minor(variant.price_vnd, rate)
                if rate and variant.price_vnd is not None
                else None,
                variant_revision=variant.revision,
                variant_id=variant.id,
                weight_grams=variant.weight_grams,
                includes_bike=product.kind == "bike",
                stock=[],
            )
            items[variant.sku]._product_kind = product.kind
        if stock is not None and (
            locked_stock is None
            or (stock.store_id, stock.variant_id, stock.lot) in locked_stock
        ):
            stores = items[variant.sku].stock
            if not stores or stores[-1].store_id != stock.store_id:
                stores.append(
                    StoreStock(store_id=stock.store_id, available=0, revision=0)
                )
            store = stores[-1]
            store.available += available
            store.revision += stock.revision
            store._lots[stock.lot] = available
    return list(items.values())


@router.get("/cart")
def get_cart(request: Request, response: Response, db: Database) -> CartView:
    with db.begin():
        try:
            checkout = active_checkout(request, response, db, start=False)
        except HTTPException as error:
            if error.status_code != 404:
                raise
            # Most visitors only look: their cart is written with its first item.
            return cart_view(db, Cart(checkout_id=unwritten_cart, revision=1))
        cart = cart_view(db, locked_cart(db, checkout))
        cart.pending_order_id = db.scalar(
            select(Order.id).where(
                Order.checkout_id == checkout.id,
                Order.state.in_(("pending", "checking")),
            )
        )
        return cart


def cart_full(db: Session, checkout_id: UUID) -> bool:
    lines = db.scalar(
        select(func.count())
        .select_from(CartLine)
        .where(CartLine.checkout_id == checkout_id)
    )
    return (lines or 0) >= max_cart_lines


def edit_line(
    sku: str,
    expected: CartVersion,
    quantity: int,
    request: Request,
    response: Response,
    db: Database,
) -> CartView:
    with db.begin():
        cart = locked_edit_cart(db, request, response, expected)
        variant = db.scalar(
            select(Variant).where(Variant.sku == sku).with_for_update(read=True)
        )
        if variant is None:
            raise HTTPException(404, detail={"code": "unknown_sku"})
        line = db.get(CartLine, (cart.checkout_id, variant.id))
        if quantity:
            if variant.price_vnd is None:
                raise conflict("price_unverified", sku=sku, revision=cart.revision)
            stock = (
                db.scalar(
                    select(func.sum(sellable_quantity()))
                    .select_from(Inventory)
                    .join(Variant, Variant.id == Inventory.variant_id)
                    .join(Product, Product.id == Variant.product_id)
                    .where(Inventory.variant_id == variant.id)
                )
                or 0
            )
            if quantity > stock:
                raise conflict("stock_unavailable", sku=sku, revision=cart.revision)
            if line is None:
                if cart_full(db, cart.checkout_id):
                    raise conflict("cart_full", sku=sku, revision=cart.revision)
                db.add(
                    CartLine(
                        checkout_id=cart.checkout_id,
                        variant_id=variant.id,
                        quantity=quantity,
                    )
                )
                cart.revision += 1
            elif line.quantity != quantity:
                if line.bike_unit_id:
                    raise conflict("bike_item_quantity_fixed")
                line.quantity = quantity
                cart.revision += 1
        elif line is not None:
            db.delete(line)
            cart.revision += 1
        db.flush()
        return cart_view(db, cart)


@router.put("/cart/lines/{sku}", dependencies=[Depends(require_origin)])
def set_line(
    sku: Sku, data: CartEdit, request: Request, response: Response, db: Database
) -> CartView:
    return edit_line(sku, data, data.quantity, request, response, db)


@router.delete("/cart/lines/{sku}", dependencies=[Depends(require_origin)])
def delete_line(
    sku: Sku,
    checkout_id: UUID,
    revision: Annotated[int, Field(gt=0)],
    request: Request,
    response: Response,
    db: Database,
) -> CartView:
    return edit_line(
        sku,
        CartVersion(checkout_id=checkout_id, revision=revision),
        0,
        request,
        response,
        db,
    )


class ServiceEdit(ServiceSelection, CartVersion):
    pass


def edit_service(
    db: Database,
    request: Request,
    response: Response,
    expected: CartVersion,
    service_id: UUID | None,
    data: ServiceEdit | None,
) -> CartView:
    with db.begin():
        cart = locked_edit_cart(db, request, response, expected)
        row = db.get(CartService, service_id) if service_id else None
        if service_id is not None and (
            row is None or row.checkout_id != cart.checkout_id
        ):
            raise HTTPException(404, detail={"code": "cart_service_not_found"})
        if data is None:
            assert row is not None
            db.delete(row)
        else:
            service = db.get(Service, data.service)
            if (
                service is None
                or not service.active
                or service.assessment
                or db.get(Store, data.store_id) is None
            ):
                raise HTTPException(422, detail={"code": "invalid_service_or_store"})
            if (
                not on_grid(data.starts_at)
                or data.starts_at <= database_time(db)
                or any(not sku or len(sku) > 128 for sku in data.goods_skus)
                or len(set(data.goods_skus)) != len(data.goods_skus)
                or (data.fit_pin is not None and not data.goods_skus)
            ):
                raise HTTPException(422, detail={"code": "invalid_service_selection"})
            if row is None:
                count = db.scalar(
                    select(func.count())
                    .select_from(CartService)
                    .where(CartService.checkout_id == cart.checkout_id)
                )
                if count is not None and count >= 100:
                    raise conflict("too_many_services")
                row = CartService(id=uuid4(), checkout_id=cart.checkout_id)
                db.add(row)
            row.service_code = data.service
            row.store_id = data.store_id
            row.starts_at = data.starts_at
            row.goods_skus = sorted(data.goods_skus)
            row.fit_pin = data.fit_pin
        cart.revision += 1
        db.flush()
        return cart_view(db, cart)


@router.post("/cart/services", status_code=201, dependencies=[Depends(require_origin)])
def add_cart_service(
    data: ServiceEdit, request: Request, response: Response, db: Database
) -> CartView:
    return edit_service(db, request, response, data, None, data)


@router.put("/cart/services/{service_id}", dependencies=[Depends(require_origin)])
def update_cart_service(
    service_id: UUID,
    data: ServiceEdit,
    request: Request,
    response: Response,
    db: Database,
) -> CartView:
    return edit_service(db, request, response, data, service_id, data)


@router.delete("/cart/services/{service_id}", dependencies=[Depends(require_origin)])
def remove_cart_service(
    service_id: UUID,
    data: CartVersion,
    request: Request,
    response: Response,
    db: Database,
) -> CartView:
    return edit_service(db, request, response, data, service_id, None)


def project_checkout(
    data: QuoteRequest,
    request: Request,
    response: Response,
    db: Database,
    *,
    preview: bool,
) -> tuple[Checkout, CartView, CheckoutOffer, PickupSlot | None, datetime | None]:
    # A preview leaves a guest's checkout with the guest, so ask the session who it is.
    payer = (
        require_cash_customer(request, db) if pays_cash(data.payment_method) else None
    )
    checkout = active_checkout(request, response, db, create=not preview)
    if checkout.id != data.checkout_id:
        raise HTTPException(404, detail={"code": "checkout_not_found"})
    cart = locked_cart(db, checkout)
    check_revision(cart, data.revision)
    validate_targets(db, checkout, cart)
    snapshot = cart_view(db, cart)
    now = snapshot.server_time
    rate = checkout_rate(db, data, snapshot, now)
    if payer is not None:
        limit_open_orders(db, payer, cart)
    services = service_offers(db, snapshot, data, rate)
    keys = {day_key(service.store_id, service.starts_at) for service in services}
    bind_fit(
        cart=snapshot,
        services=services,
        pairs=fit_pairs(
            db, {service.fit_pin for service in services if service.fit_pin is not None}
        ),
    )
    if services and not fits(db, load_days(db, keys), services, now):
        raise conflict("workshop_unavailable", revision=cart.revision)
    rule = active_rule(db) if checkout.user_id is not None else None
    if data.reward_points and (
        checkout.user_id is None
        or data.reward_points > balance(db, checkout.user_id, now)
    ):
        raise conflict("reward_balance_changed", revision=cart.revision)
    credit = (
        usable_trade_in(
            db,
            checkout.user_id,
            data.trade_in_id,
            cart.revision,
            pickup=data.pickup_store_id is not None,
        )
        if data.trade_in_id is not None
        else None
    )
    offer = quote_view(
        data,
        snapshot,
        rate,
        delivery_routes(db, data.delivery_locality),
        shipping_bands(db, data.delivery_locality),
        load_discounts(db, data.discount_codes),
        now,
        services,
        rule,
        trade_in_vnd=credit.credit_vnd if credit is not None else None,
    )
    if offer.deposit_minor:
        owner = checkout.user_id or checkout.guest_id
        assert owner is not None
        limit_open_orders(db, owner, cart, deposit=True)
    slot = None
    earliest = None
    if data.pickup_store_id is not None:
        if db.get(Store, data.pickup_store_id) is None:
            raise HTTPException(422, detail={"code": "unknown_store"})
        if offer.transfer_days is None:
            if not preview and data.pickup_slot_id is None:
                raise conflict("slot_unavailable", revision=cart.revision)
            earliest = earliest_pickup(
                now,
                now,
                any(item.includes_bike for item in snapshot.lines),
                [service.ends_at for service in services if service.goods_skus],
            )
            if data.pickup_slot_id is not None:
                slot = db.get(PickupSlot, data.pickup_slot_id)
                if slot is None or not slot_available(
                    db, slot, now, earliest, data.pickup_store_id
                ):
                    raise conflict("slot_unavailable", revision=cart.revision)
                if offer.deposit_minor and slot.ends_at > now + deposit_hold:
                    raise conflict("deposit_slot_too_late", revision=cart.revision)
    return checkout, snapshot, offer, slot, earliest


def first_pickup_slot(
    db: Database, store_id: int | None, now: datetime, earliest: datetime, deposit: int
) -> PickupSlot | None:
    slots = db.scalars(
        select(PickupSlot)
        .where(
            PickupSlot.store_id == store_id,
            PickupSlot.starts_at >= earliest,
            PickupSlot.starts_at > now,
            ~PickupSlot.closed,
            PickupSlot.capacity > 0,
        )
        .order_by(PickupSlot.starts_at, PickupSlot.id)
    )
    return next(
        (
            slot
            for slot in slots
            if slot_available(db, slot, now, earliest, store_id)
            and not (deposit and slot.ends_at > now + deposit_hold)
        ),
        None,
    )


class PickupEstimate(BaseModel):
    store_id: int
    available: int
    starts_at: datetime | None = None
    transfer_days: tuple[int, int] | None = None


@router.get("/pickup-estimate/{sku}")
def pickup_estimate(
    sku: Annotated[str, Path(min_length=1, max_length=120)],
    db: Database,
    response: Response,
    locale: Literal["vi", "en"] = "vi",
) -> list[PickupEstimate]:
    response.headers["Cache-Control"] = "no-store"
    rows = db.execute(
        select(Variant, Product, Inventory, sellable_quantity())
        .join(Product, Variant.product_id == Product.id)
        .outerjoin(Inventory, Inventory.variant_id == Variant.id)
        .where(Variant.sku == sku, priced_variant())
        .order_by(Inventory.store_id, Inventory.lot)
    )
    items = goods_view(
        (1, variant, product, stock, available, None, None)
        for variant, product, stock, available in rows
    )
    if not items:
        return []
    item = items[0]
    now = database_time(db)
    cart = CartView(
        checkout_id=unwritten_cart, revision=1, server_time=now, lines=items
    )
    earliest = earliest_pickup(now, now, item.includes_bike, [])
    counts = {stock.store_id: stock.available for stock in item.stock}
    discounts = DiscountTerms(db.get_one(DiscountPolicy, 1), [])
    in_stock = any(counts.values())
    estimates = []
    for store_id in db.scalars(select(Store.id).order_by(Store.id)):
        row = PickupEstimate(store_id=store_id, available=counts.get(store_id, 0))
        estimates.append(row)
        if not in_stock:
            continue
        data = QuoteRequest(
            checkout_id=cart.checkout_id,
            revision=cart.revision,
            locale=locale,
            pickup_store_id=store_id,
        )
        rate = checkout_rate(db, data, cart, now)
        try:
            offer = quote_view(data, cart, rate, [], [], discounts, now, [])
        except HTTPException as error:
            if error.status_code != 409:
                raise
            continue
        row.transfer_days = offer.transfer_days
        if row.transfer_days is None:
            slot = first_pickup_slot(db, store_id, now, earliest, offer.deposit_minor)
            if slot is not None:
                row.starts_at = slot.starts_at
    return estimates


@router.post("/quotes/preview", dependencies=[Depends(require_origin)])
def preview_quote(
    data: QuoteRequest, request: Request, response: Response, db: Database
) -> PreviewView:
    with db.begin():
        _, snapshot, offer, _, earliest = project_checkout(
            data, request, response, db, preview=True
        )
        first_slot = None
        if earliest is not None:
            first_slot = first_pickup_slot(
                db,
                data.pickup_store_id,
                snapshot.server_time,
                earliest,
                offer.deposit_minor,
            )
        return PreviewView(
            **offer.model_dump(),
            first_pickup_slot_id=first_slot.id if first_slot is not None else None,
            pickup_earliest_at=earliest,
        )


@router.post("/quotes", status_code=201, dependencies=[Depends(require_origin)])
def create_quote(
    data: QuoteRequest, request: Request, response: Response, db: Database
) -> QuoteView:
    with db.begin():
        checkout, snapshot, offer, slot, _ = project_checkout(
            data, request, response, db, preview=False
        )
        quote = Quote(
            checkout_id=snapshot.checkout_id,
            cart_revision=snapshot.revision,
            rate_id=offer.rate_id,
            expires_at=snapshot.server_time + timedelta(minutes=10),
            snapshot={},
        )
        db.add(quote)
        db.flush()
        now = snapshot.server_time
        today = now.astimezone(local_time).date()
        planned = {row.store_id: row.promised_on for row in offer.delivery_routes}
        view = QuoteView(
            **offer.model_dump(),
            quote_id=quote.id,
            expires_at=quote.expires_at,
            delivery_estimates=[
                StoreEstimate(
                    store_id=route.store_id,
                    **estimate(
                        db, route, planned[route.store_id], today, now
                    ).model_dump(),
                )
                for route in delivery_routes(db, data.delivery_locality)
                if route.store_id in planned
            ],
            point_offer=fitting_offer(
                db,
                checkout.user_id,
                {service.service for service in offer.services},
                earned_points(
                    1,
                    offer.total_minor
                    - offer.fee_minor
                    - sum(service.net_minor for service in offer.services),
                    db.get(ExchangeRate, offer.rate_id) if offer.rate_id else None,
                ),
                now,
            )
            if checkout.user_id is not None and offer.reward_rule_version is not None
            else None,
        )
        quote.snapshot = {
            "principal": str(checkout.user_id or checkout.guest_id),
            "request": data.model_dump(mode="json"),
            "cart": snapshot.model_dump(mode="json"),
            "quote": view.model_dump(mode="json"),
            "fit_pairs": fit_snapshot(offer.services),
            "slot_window": [slot.starts_at.isoformat(), slot.ends_at.isoformat()]
            if slot
            else None,
        }
        return view


def delivery_routes(db: Database, locality: str | None) -> list[DeliveryCoverage]:
    if locality is None:
        return []
    parent = db.scalar(
        select(DeliveryLocality)
        .where(DeliveryLocality.code == locality, DeliveryLocality.active)
        .with_for_update(read=True)
    )
    if parent is None:
        return []
    return list(
        db.scalars(
            select(DeliveryCoverage)
            .where(DeliveryCoverage.locality == locality, DeliveryCoverage.active)
            .order_by(DeliveryCoverage.store_id)
            .with_for_update(read=True)
        )
    )


def shipping_bands(
    db: Database, locality: str | None, *, lock: bool = True
) -> list[ShippingWeightBand]:
    if locality is None:
        return []
    query = (
        select(ShippingWeightBand)
        .where(ShippingWeightBand.locality == locality, ShippingWeightBand.active)
        .order_by(ShippingWeightBand.max_weight_grams)
    )
    return list(db.scalars(query.with_for_update(read=True) if lock else query))


def band_for(
    weight_grams: int, bands: list[ShippingWeightBand]
) -> ShippingWeightBand | None:
    """The first of the ascending bands that holds this weight."""
    return next((row for row in bands if weight_grams <= row.max_weight_grams), None)


def quote_rate(db: Database, locale: str, now: datetime) -> ExchangeRate | None:
    if locale == "vi":
        return None
    rate = charge_rate(db, now.astimezone(local_time).date())
    if rate is None:
        raise HTTPException(
            503,
            detail={"code": "exchange_rate_unavailable"},
            headers={"Retry-After": "60"},
        )
    return rate


def checkout_rate(
    db: Database, data: QuoteRequest, cart: CartView, now: datetime
) -> ExchangeRate | None:
    if data.payment_method == "bank_transfer":
        if bank_account() is None:
            raise conflict("bank_transfer_disabled")
        return None
    if data.payment_method is not None:
        if not cash_enabled():
            raise conflict("cash_disabled")
        return None
    # Deposits and the cash that follows them are only in VND, in either language.
    # shortcut: a fee or service that alone lifts the total past the limit stays in USD.
    if sum(item.quantity * (item.unit_vnd or 0) for item in cart.lines) > (
        charge_maximum
    ):
        return None
    return quote_rate(db, data.locale, now)


def promised_date(today: date, coverage: DeliveryCoverage) -> date:
    earliest = today + timedelta(days=coverage.lead_days)
    offset = min(
        (weekday - earliest.weekday()) % 7 for weekday in coverage.service_days
    )
    return earliest + timedelta(days=offset)


def service_offers(
    db: Database,
    cart: CartView,
    data: QuoteRequest,
    rate: ExchangeRate | None,
    *,
    lock: bool = False,
) -> list[ServiceOffer]:
    services = services_by_code(db, {row.service for row in cart.services}, lock=lock)
    workshop_skus = {sku for row in cart.services for sku in row.goods_skus}
    accessory_skus = set()
    if workshop_skus:
        accessory_skus = set(
            db.scalars(
                select(Variant.sku)
                .join(Product, Product.id == Variant.product_id)
                .where(
                    Variant.id.in_(
                        item.variant_id
                        for item in cart.lines
                        if item.sku in workshop_skus
                    ),
                    Product.kind == "accessory",
                )
            )
        )
    offers = []
    for row in cart.services:
        service = services.get(row.service)
        if service is None or service.assessment or not service.active:
            raise conflict("service_unavailable", revision=cart.revision)
        gross = charge_minor(service.price_vnd, rate)
        fee = no_show_fee(gross)
        offers.append(
            ServiceOffer(
                **row.model_dump(),
                service_revision=service.revision,
                name=service.name_vi if data.locale == "vi" else service.name_en,
                ends_at=row.starts_at + timedelta(minutes=service.minutes),
                gross_minor=gross,
                net_minor=gross,
                no_show_fee_minor=fee,
                no_show_refund_minor=gross - fee,
                fitted_return_terms=(
                    FittedReturnTerms()
                    if accessory_skus.intersection(row.goods_skus)
                    else None
                ),
            )
        )
    return offers


def bind_fit(
    cart: CartView, services: list[ServiceOffer], pairs: dict[str, FitPair]
) -> None:
    variants = {line.sku: line.variant_id for line in cart.lines}
    for service in services:
        if service.fit_pin is None:
            continue
        pair = pairs.get(service.fit_pin)
        if pair is None or pair.units.keys() != {
            variants.get(sku) for sku in service.goods_skus
        }:
            raise conflict("workshop_fit_unavailable", revision=cart.revision)
        service._fit_pair = pair


def fit_snapshot(services: list[ServiceOffer]) -> dict[str, dict[str, object]]:
    return {
        str(service.id): service._fit_pair.model_dump(mode="json")
        for service in services
        if service._fit_pair is not None
    }


def quote_view(
    data: QuoteRequest,
    cart: CartView,
    rate: ExchangeRate | None,
    routes: list[DeliveryCoverage],
    bands: list[ShippingWeightBand],
    discounts: DiscountTerms,
    now: datetime,
    services: list[ServiceOffer],
    reward_rule: RewardRule | None = None,
    *,
    delivery_day: date | None = None,
    trade_in_vnd: int | None = None,
) -> CheckoutOffer:
    if not cart.lines and not services:
        raise conflict("cart_empty", revision=cart.revision)
    physical_destination = (
        data.pickup_store_id is not None or data.delivery_locality is not None
    )
    if bool(cart.lines) != physical_destination:
        raise conflict(
            "physical_destination_required"
            if cart.lines
            else "physical_destination_unused",
            revision=cart.revision,
        )
    today = now.astimezone(local_time).date()
    delivery_day = delivery_day or today
    preferred_stores = None
    workshop_stores: dict[str, int] = {}
    if data.delivery_locality is not None:
        if not routes:
            raise conflict("delivery_unserved", revision=cart.revision)
        workshop_stores = {
            sku: service.store_id
            for service in services
            if service._fit_pair is None
            for sku in service.goods_skus
        }
        preferred_stores = [
            route.store_id
            for route in sorted(
                routes,
                key=lambda row: (promised_date(delivery_day, row), row.store_id),
            )
        ]
        for store_id in preferred_stores:
            if all(store == store_id for store in workshop_stores.values()) and all(
                any(
                    stock.store_id == store_id and stock.available >= item.quantity
                    for stock in item.stock
                )
                for item in cart.lines
            ):
                preferred_stores = [store_id]
                break
    allocations: list[Allocation] = []
    fitted: Counter[tuple[int, int, str]] = Counter()
    for service in services:
        if service._fit_pair is None:
            continue
        if data.pickup_store_id not in (None, service.store_id) or (
            preferred_stores is not None
            and service.store_id not in {route.store_id for route in routes}
        ):
            raise conflict("workshop_goods_unavailable", revision=cart.revision)
        fitted.update(
            (variant, service.store_id, lot)
            for variant, lot in service._fit_pair.units.items()
        )
    gross_vnd = 0
    for item in cart.lines:
        if item.unit_vnd is None:
            raise conflict("price_unverified", sku=item.sku, revision=cart.revision)
        gross_vnd += item.quantity * item.unit_vnd
        remaining = item.quantity
        unit_minor = charge_minor(item.unit_vnd, rate)
        selected: dict[int, Allocation] = {}
        for (variant, store, lot), count in fitted.items():
            if variant != item.variant_id:
                continue
            available = next(
                (
                    stock._lots.get(lot, 0)
                    for stock in item.stock
                    if stock.store_id == store
                ),
                0,
            )
            if count > min(remaining, available):
                raise conflict(
                    "workshop_goods_unavailable", sku=item.sku, revision=cart.revision
                )
            allocation = selected.setdefault(
                store,
                Allocation(
                    sku=item.sku,
                    store_id=store,
                    quantity=0,
                    unit_minor=unit_minor,
                    variant_id=item.variant_id,
                ),
            )
            allocation.quantity += count
            allocation._lots[lot] = count
            remaining -= count
        if preferred_stores is None:
            rows = sorted(
                item.stock,
                key=lambda stock: (
                    stock.store_id != data.pickup_store_id,
                    stock.store_id,
                ),
            )
        else:
            stock_by_store = {stock.store_id: stock for stock in item.stock}
            workshop_store = workshop_stores.get(item.sku)
            rows = [
                stock_by_store[store]
                for store in preferred_stores
                if store in stock_by_store and workshop_store in (None, store)
            ]
        for stock in rows:
            for lot, available in stock._lots.items():
                count = min(
                    available - fitted[item.variant_id, stock.store_id, lot], remaining
                )
                if count:
                    allocation = selected.setdefault(
                        stock.store_id,
                        Allocation(
                            sku=item.sku,
                            store_id=stock.store_id,
                            quantity=0,
                            unit_minor=unit_minor,
                            variant_id=item.variant_id,
                        ),
                    )
                    allocation._lots[lot] = allocation._lots.get(lot, 0) + count
                    allocation.quantity += count
                    remaining -= count
        allocations.extend(selected.values())
        if remaining:
            raise conflict(
                "workshop_goods_unavailable"
                if item.sku in workshop_stores
                else "stock_unavailable",
                sku=item.sku,
                revision=cart.revision,
            )
    for service in services:
        if service._fit_pair is not None:
            continue
        for sku in service.goods_skus:
            matching = [line for line in allocations if line.sku == sku]
            if (
                not matching
                or any(line.store_id != service.store_id for line in matching)
                or data.pickup_store_id not in (None, service.store_id)
            ):
                raise conflict(
                    "workshop_goods_unavailable", sku=sku, revision=cart.revision
                )
    origins = {item.store_id for item in allocations}
    selected_routes = [
        DeliveryRoute(
            store_id=route.store_id,
            fee_vnd=0,
            promised_on=promised_date(delivery_day, route),
            coverage_revision=route.revision,
        )
        for route in routes
        if route.store_id in origins
    ]
    weight_grams = None
    weight_band = None
    fee_minor = 0
    if data.delivery_locality is not None:
        weight_grams = 0
        for item in cart.lines:
            if item.weight_grams is None:
                raise conflict(
                    "delivery_weight_missing", sku=item.sku, revision=cart.revision
                )
            weight_grams += item.weight_grams * item.quantity
        band = band_for(weight_grams, bands)
        if band is None:
            raise conflict("delivery_weight_unserved", revision=cart.revision)
        weight_band = WeightBandView(
            max_weight_grams=band.max_weight_grams,
            fee_vnd=band.fee_vnd,
            revision=band.revision,
        )
        fee_minor = charge_minor(band.fee_vnd, rate)
    transfer = data.pickup_store_id is not None and origins != {data.pickup_store_id}
    if transfer and data.pickup_slot_id is not None:
        raise conflict("transfer_slot_unavailable", revision=cart.revision)
    gross_minor = sum(item.quantity * item.unit_minor for item in allocations)
    saving, applied = discount_total(discounts, now, gross_vnd, gross_minor, rate)
    reward_earn = reward_vnd = reward_minor = 0
    if data.reward_points:
        if data.discount_codes:
            raise conflict("reward_with_discount_code", revision=cart.revision)
        reward_vnd = reward_value(reward_rule, data.reward_points, gross_vnd)
        assert reward_rule is not None and reward_rule.max_percent is not None
        reward_minor = min(
            charge_minor(reward_vnd, rate), gross_minor * reward_rule.max_percent // 100
        )
        if not reward_minor:
            raise conflict("reward_below_minimum", revision=cart.revision)
    # Trade-in credit goes on the bikes alone and never past their price.
    bikes = {item.sku for item in cart.lines if item._product_kind == "bike"}
    trade_in_minor = 0
    if data.trade_in_id is not None:
        assert trade_in_vnd is not None
        if data.discount_codes or data.reward_points:
            raise conflict("trade_in_with_discount", revision=cart.revision)
        bike_vnd = sum(
            item.quantity * item.unit_vnd
            for item in cart.lines
            if item.sku in bikes and item.unit_vnd is not None
        )
        bike_minor = sum(
            item.quantity * item.unit_minor for item in allocations if item.sku in bikes
        )
        trade_in_minor = (
            bike_minor
            if trade_in_vnd >= bike_vnd
            else min(charge_minor(trade_in_vnd, rate), bike_minor)
        )
        if not trade_in_minor:
            raise conflict("trade_in_needs_bike", revision=cart.revision)
    if reward_rule is not None and reward_rule.earn_vnd is not None:
        reward_earn = earned_points(
            reward_rule.earn_vnd,
            gross_minor - saving - reward_minor - trade_in_minor,
            rate,
        )
    shares = allocate_discount(
        [
            (item.unit_minor, item.quantity)
            if not trade_in_minor or item.sku in bikes
            else (0, 0)
            for item in allocations
        ],
        saving + reward_minor + trade_in_minor,
    )
    for allocation, (base, extra) in zip(allocations, shares, strict=True):
        allocation.unit_discount_minor = base
        allocation.extra_discount_units = extra
    total = (
        gross_minor
        - saving
        - reward_minor
        - trade_in_minor
        + fee_minor
        + sum(row.net_minor for row in services)
    )
    currency: Literal["VND", "USD"] = "VND" if rate is None else "USD"
    deposit_minor = 0
    if data.payment_method is None:
        if currency == "VND" and deposit_for(total) > charge_maximum:
            # No store or way of delivery makes this payable, so it has its own answer.
            raise conflict("deposit_above_maximum")
        if (
            currency == "VND"
            and total > charge_maximum
            and data.pickup_store_id is not None
            and not transfer
            and not services
        ):
            deposit_minor = deposit_for(total)
        check_charge(
            deposit_minor or total,
            currency,
            1
            if deposit_minor
            else len(positive_lines(allocations))
            + int(fee_minor > 0)
            + sum(row.net_minor > 0 for row in services),
        )
    elif data.payment_method == "bank_transfer":
        # Above it an order needs a deposit, which only the card way asks for.
        if not 0 < total <= charge_maximum:
            raise conflict("bank_transfer_ineligible", revision=cart.revision)
    elif reason := cash_refusal(cart, data, allocations, services, total, transfer):
        raise conflict("cash_ineligible", revision=cart.revision, reason=reason)
    return CheckoutOffer(
        checkout_id=data.checkout_id,
        cart_revision=cart.revision,
        server_time=now,
        currency=currency,
        rate_id=rate.id if rate is not None else None,
        rate_stale=rate is not None and rate.effective_on < today,
        pickup_store_id=data.pickup_store_id,
        pickup_slot_id=data.pickup_slot_id,
        delivery_routes=selected_routes,
        fee_minor=fee_minor,
        shipping_weight_grams=weight_grams,
        weight_band=weight_band,
        transfer_days=(3, 5) if transfer else None,
        allocations=allocations,
        discount_policy_revision=discounts.policy.revision,
        discount_minor=saving,
        discounts=applied,
        reward_rule_version=reward_rule.version
        if reward_rule is not None and reward_rule.earn_vnd is not None
        else None,
        reward_points=data.reward_points,
        reward_minor=reward_minor,
        reward_vnd=reward_vnd,
        reward_earn_points=reward_earn,
        trade_in_id=data.trade_in_id,
        trade_in_minor=trade_in_minor,
        deposit_minor=deposit_minor,
        total_minor=total,
        payment_method=data.payment_method,
        services=services,
        fulfilment="pickup"
        if data.pickup_store_id is not None
        else "delivery"
        if physical_destination
        else "service",
    )


def cash_refusal(
    cart: CartView,
    data: QuoteRequest,
    allocations: list[Allocation],
    services: list[ServiceOffer],
    total: int,
    transfer: bool,
) -> str | None:
    if total <= 0 or not allocations:
        return "nothing_to_collect"
    if services:
        return "services"
    if data.payment_method == "cash_pickup":
        return "transfer" if data.pickup_store_id is None or transfer else None
    if any(item._product_kind != "accessory" for item in cart.lines):
        return "delivery_goods"
    if total >= 1_000_000:
        return "delivery_total"
    if (
        data.delivery_locality is None
        or len({item.store_id for item in allocations}) != 1
    ):
        return "delivery_split"
    return None


def positive_lines(allocations: list[Allocation]) -> dict[tuple[str, int], int]:
    grouped: dict[tuple[str, int], int] = {}
    for item in allocations:
        net = item.unit_minor - item.unit_discount_minor
        for price, count in (
            (net, item.quantity - item.extra_discount_units),
            (net - 1, item.extra_discount_units),
        ):
            if price > 0 and count:
                key = (item.sku, price)
                grouped[key] = grouped.get(key, 0) + count
    return grouped


def validate_targets(db: Database, checkout: Checkout, cart: Cart) -> None:
    from tori.handover import lock_handover_orders, owned_bike

    targets = db.scalars(
        select(CartLine.bike_unit_id)
        .where(
            CartLine.checkout_id == cart.checkout_id, CartLine.bike_unit_id.is_not(None)
        )
        .distinct()
        .order_by(CartLine.bike_unit_id)
    ).all()
    if not targets:
        return
    if not checkout.user_id:
        raise conflict("bike_unavailable")
    order_ids: set[UUID] = set()
    for target in targets:
        assert target is not None
        order, _, _ = owned_bike(db, checkout.user_id, target, lock=False)
        order_ids.add(order.id)
    lock_handover_orders(db, order_ids)
    for target in targets:
        assert target is not None
        owned_bike(db, checkout.user_id, target)
