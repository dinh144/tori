"""Selling to a person at the desk, and the cash count of the desk's till.

A sale is an ordinary order that is paid in cash and collected in one step: every list,
report, return and warranty reads it like a web order collected at this store.
"""

import hashlib
import secrets
from collections import Counter
from datetime import datetime, timedelta
from typing import Annotated, Any, Literal
from uuid import UUID, uuid4, uuid5

from fastapi import APIRouter, HTTPException, Path, Query, Request, Response
from pydantic import (
    BaseModel,
    Field,
    StringConstraints,
    field_validator,
    model_validator,
)
from sqlalchemy import BigInteger, case, cast, func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, aliased

from tori.accents import fold, folded
from tori.account import Mailbox
from tori.address import with_dots
from tori.admin_audit import audit_change, changed, fields, product_names
from tori.auth import token_hash
from tori.availability import sellable_quantity, sellable_variant
from tori.cash import confirm_cash, hold_till
from tori.checkout import (
    CartView,
    CheckoutOffer,
    QuoteRequest,
    QuoteView,
    cash_phone,
    conflict,
    goods_view,
    max_cart_lines,
    max_line_quantity,
    quote_view,
)
from tori.db import Database
from tori.discounts import AppliedCode, load_discounts
from tori.fulfilment import (
    counter_sale,
    mutation,
    order_repair,
    record,
    require_store,
    staff_user,
)
from tori.models import (
    Appointment,
    Checkout,
    GuestSession,
    Inventory,
    Order,
    OrderHistory,
    OrderLine,
    Payment,
    PickupSlot,
    Product,
    ProductTranslation,
    Quote,
    Store,
    TillShift,
    User,
    Variant,
)
from tori.orders import (
    IdempotencyKey,
    expire_due,
    lock_inventory,
    lock_variants,
    move,
    queue_confirmation,
    snapshot_fulfilment,
)
from tori.rates import database_time
from tori.staff_desk import order_scope
from tori.warranty_terms import variant_terms

router = APIRouter(prefix="/admin")
StoreId = Annotated[int, Path(gt=0, le=2_147_483_647)]
Cash = Annotated[int, Field(ge=0, le=99_999_999_999, strict=True)]


class Takings(BaseModel):
    """Cash recorded at this store during the shift, by where it came from."""

    counter: int = 0
    pickups: int = 0
    deliveries: int = 0
    paid_back: int = 0


class ShiftView(BaseModel):
    id: UUID
    opened_at: datetime
    opened_by: str
    opening_vnd: int
    closed_at: datetime | None
    closed_by: str | None
    counted_vnd: int | None
    # Only administrators see these before the till is counted.
    expected_vnd: int | None
    takings: Takings | None
    difference_vnd: int | None
    note: str | None


class TillView(BaseModel):
    shift: ShiftView | None
    past: list[ShiftView]


class TillOpening(BaseModel):
    opening_vnd: Cash


class TillClosing(BaseModel):
    counted_vnd: Cash
    note: (
        Annotated[str, StringConstraints(strip_whitespace=True, max_length=500)] | None
    ) = None


def takings(db: Session, shift: TillShift) -> Takings:
    refund = OrderHistory.operation.startswith("cash:refund:")
    door = OrderHistory.operation.startswith("deliver:")
    source = case(
        (refund, "paid_back"),
        (door, "deliveries"),
        (Appointment.slot_id == shift.slot_id, "counter"),
        else_="pickups",
    )
    # shortcut: reads the history of the shift's hours without an index on the time,
    # add one when the table has hundreds of thousands of rows.
    query = (
        select(
            source,
            func.sum(cast(OrderHistory.details["amount_minor"].astext, BigInteger)),
        )
        .outerjoin(Appointment, Appointment.order_id == OrderHistory.order_id)
        .where(
            or_(refund, door, OrderHistory.operation == "collect"),
            OrderHistory.details["store_id"].astext == str(shift.store_id),
            OrderHistory.recorded_at >= shift.opened_at,
        )
        .group_by(source)
    )
    if shift.closed_at is not None:
        query = query.where(OrderHistory.recorded_at < shift.closed_at)
    return Takings(**{name: int(amount or 0) for name, amount in db.execute(query)})


def expected_cash(shift: TillShift, taken: Takings) -> int:
    incoming = taken.counter + taken.pickups + taken.deliveries
    return shift.opening_vnd + incoming - taken.paid_back


def till_view(db: Session, actor: User, store_id: int) -> TillView:
    if db.get(Store, store_id) is None:
        raise HTTPException(404, detail={"code": "fulfilment_not_found"})
    # Past shifts add up to turnover: a clerk sees only the count just finished.
    limit = 20 if actor.role == "admin" else 1
    opened = select(TillShift).where(TillShift.store_id == store_id)
    current = db.scalar(opened.where(TillShift.closed_at.is_(None)))
    past = db.scalars(
        opened.where(TillShift.closed_at.is_not(None))
        .order_by(TillShift.closed_at.desc())
        .limit(limit)
    ).all()
    rows = [*([current] if current else []), *past]
    ids = {row.opened_by for row in rows} | {row.closed_by for row in rows}
    emails = {
        row.id: row.email for row in db.scalars(select(User).where(User.id.in_(ids)))
    }

    def view(row: TillShift) -> ShiftView:
        shown = row.closed_at is not None or actor.role == "admin"
        taken = takings(db, row) if shown else None
        expected = row.expected_vnd
        if expected is None and taken is not None:
            expected = expected_cash(row, taken)
        return ShiftView(
            id=row.id,
            opened_at=row.opened_at,
            opened_by=emails[row.opened_by],
            opening_vnd=row.opening_vnd,
            closed_at=row.closed_at,
            closed_by=emails[row.closed_by] if row.closed_by else None,
            counted_vnd=row.counted_vnd,
            expected_vnd=expected,
            takings=taken,
            difference_vnd=row.counted_vnd - row.expected_vnd
            if row.counted_vnd is not None and row.expected_vnd is not None
            else None,
            note=row.note,
        )

    return TillView(
        shift=view(current) if current else None, past=[view(row) for row in past]
    )


@router.get("/till/{store_id}")
def till(
    store_id: StoreId, request: Request, response: Response, db: Database
) -> TillView:
    response.headers["Cache-Control"] = "no-store"
    with db.begin():
        actor = staff_user(request, db)
        require_store(actor, store_id)
        return till_view(db, actor, store_id)


@router.post("/till/{store_id}", status_code=201, dependencies=mutation)
def open_shift(
    store_id: StoreId,
    data: TillOpening,
    request: Request,
    response: Response,
    db: Database,
) -> TillView:
    response.headers["Cache-Control"] = "no-store"
    with db.begin():
        actor = staff_user(request, db)
        require_store(actor, store_id)
        # Two people opening the till of one store wait for each other here.
        if db.get(Store, store_id, with_for_update={"key_share": True}) is None:
            raise HTTPException(404, detail={"code": "fulfilment_not_found"})
        if hold_till(db, store_id) is not None:
            raise conflict("till_open")
        now = database_time(db)
        slot = PickupSlot(
            store_id=store_id,
            starts_at=now,
            ends_at=now + timedelta(days=1),
            capacity=0,
            closed=True,
        )
        db.add(slot)
        db.flush()
        shift = TillShift(
            store_id=store_id,
            slot_id=slot.id,
            opened_by=actor.id,
            opened_at=now,
            opening_vnd=data.opening_vnd,
        )
        db.add(shift)
        db.flush()
        audit_change(
            db,
            actor.id,
            "till.open",
            subject_id=shift.id,
            store_id=store_id,
            changes=changed(None, fields(shift, "opening_vnd")),
        )
        return till_view(db, actor, store_id)


@router.post("/till/{store_id}/{shift_id}/close", dependencies=mutation)
def close_shift(
    store_id: StoreId,
    shift_id: UUID,
    data: TillClosing,
    request: Request,
    response: Response,
    db: Database,
) -> TillView:
    response.headers["Cache-Control"] = "no-store"
    with db.begin():
        actor = staff_user(request, db)
        require_store(actor, store_id)
        # Alone: every sale that has started is in the count, every later one is refused.
        shift = db.get(TillShift, shift_id, with_for_update=True)
        if shift is None or shift.store_id != store_id:
            raise HTTPException(404, detail={"code": "shift_not_found"})
        if shift.closed_at is not None:
            raise conflict("till_closed")
        now = database_time(db)
        expected = expected_cash(shift, takings(db, shift))
        shift.closed_at, shift.closed_by = now, actor.id
        shift.expected_vnd, shift.counted_vnd = expected, data.counted_vnd
        shift.note = data.note or None
        db.get_one(PickupSlot, shift.slot_id).ends_at = now
        db.flush()
        audit_change(
            db,
            actor.id,
            "till.close",
            subject_id=shift.id,
            store_id=store_id,
            changes=changed(None, fields(shift, "expected_vnd", "counted_vnd")),
        )
        return till_view(db, actor, store_id)


class CounterItem(BaseModel):
    sku: str
    name_vi: str | None
    name_en: str | None
    options: dict[str, str]
    unit_vnd: int
    # At this store, without what is held for customers.
    available: int
    # The typed text is the whole code or bar code of this item.
    exact: bool


@router.get("/counter/{store_id}/items")
def items(
    store_id: StoreId,
    request: Request,
    response: Response,
    db: Database,
    q: Annotated[str, Query(max_length=128)],
) -> list[CounterItem]:
    response.headers["Cache-Control"] = "no-store"
    with db.begin():
        require_store(staff_user(request, db, lock=False), store_id)
        if not (term := q.strip()):
            return []
        vi, en = aliased(ProductTranslation), aliased(ProductTranslation)
        exact = or_(
            func.lower(Variant.sku) == term.lower(),
            func.coalesce(Variant.barcode, "") == term,
        )
        available = func.coalesce(func.sum(sellable_quantity()), 0)
        rows = db.execute(
            select(Variant, vi.name, en.name, available, exact)
            .join(Product, Product.id == Variant.product_id)
            .outerjoin(vi, (vi.product_id == Product.id) & (vi.locale == "vi"))
            .outerjoin(en, (en.product_id == Product.id) & (en.locale == "en"))
            .outerjoin(
                Inventory,
                (Inventory.variant_id == Variant.id) & (Inventory.store_id == store_id),
            )
            .where(
                sellable_variant(),
                Variant.price_vnd.is_not(None),
                or_(
                    exact,
                    Variant.sku.icontains(term, autoescape=True),
                    folded(vi.name.expression).contains(fold(term), autoescape=True),
                    folded(en.name.expression).contains(fold(term), autoescape=True),
                ),
            )
            .group_by(Variant.id, vi.name, en.name)
            .order_by(exact.desc(), (available > 0).desc(), Variant.sku)
            .limit(20)
        )
        return [
            CounterItem(
                sku=variant.sku,
                name_vi=name_vi,
                name_en=name_en,
                options=variant.options,
                unit_vnd=variant.price_vnd or 0,
                available=count,
                exact=whole,
            )
            for variant, name_vi, name_en, count, whole in rows
        ]


class BarcodeEdit(BaseModel):
    sku: str = Field(min_length=1, max_length=128)
    barcode: Annotated[str, StringConstraints(pattern=r"^[!-~]{4,64}$")] | None


@router.put("/barcodes", status_code=204, dependencies=mutation)
def set_barcode(data: BarcodeEdit, request: Request, db: Database) -> Response:
    with db.begin():
        actor = staff_user(request, db, admin_only=True)
        variant = db.scalar(
            select(Variant).where(Variant.sku == data.sku).with_for_update()
        )
        if variant is None:
            raise HTTPException(404, detail={"code": "unknown_sku"})
        if data.barcode is not None and db.scalar(
            select(Variant.id).where(
                Variant.id != variant.id,
                func.lower(Variant.sku) == data.barcode.lower(),
            )
        ):
            raise conflict("barcode_taken")
        before = fields(variant, "barcode")
        variant.barcode = data.barcode
        try:
            db.flush()
        except IntegrityError:
            raise conflict("barcode_taken") from None
        audit_change(
            db,
            actor.id,
            "variant.barcode",
            subject_id=data.sku,
            target=product_names(db, variant.product_id, variant.sku),
            changes=changed(before, fields(variant, "barcode")),
        )
    return Response(status_code=204)


class CounterLine(BaseModel):
    sku: str = Field(min_length=1, max_length=128)
    quantity: int = Field(gt=0, le=max_line_quantity, strict=True)


class CounterCart(BaseModel):
    locale: Literal["vi", "en"]
    lines: list[CounterLine] = Field(min_length=1, max_length=max_cart_lines)
    discount_codes: list[Annotated[str, Field(max_length=80)]] = Field(
        default_factory=list, max_length=3
    )

    @field_validator("lines")
    @classmethod
    def one_line_each(cls, lines: list[CounterLine]) -> list[CounterLine]:
        if len({line.sku for line in lines}) != len(lines):
            raise ValueError("One line for each item")
        return lines

    @field_validator("discount_codes")
    @classmethod
    def valid_codes(cls, codes: list[str]) -> list[str]:
        return QuoteRequest.valid_codes(codes)


class CounterPrice(BaseModel):
    """The cart in an address: the n-th quantity belongs to the n-th item."""

    locale: Literal["vi", "en"]
    sku: list[str] = Field(min_length=1, max_length=max_cart_lines)
    quantity: list[int] = Field(min_length=1, max_length=max_cart_lines)
    discount_code: list[str] = Field(default_factory=list, max_length=3)

    @model_validator(mode="after")
    def whole(self) -> "CounterPrice":
        self.cart()
        return self

    def cart(self) -> CounterCart:
        return CounterCart(
            locale=self.locale,
            lines=[
                CounterLine(sku=sku, quantity=quantity)
                for sku, quantity in zip(self.sku, self.quantity, strict=True)
            ],
            discount_codes=self.discount_code,
        )


Typed = Annotated[str, StringConstraints(strip_whitespace=True)] | None


class CounterOrder(CounterCart):
    # What the screen showed; another price is asked about, not charged.
    total_minor: int = Field(gt=0, strict=True)
    received_minor: Cash
    name: Typed = Field(default=None, max_length=150)
    email: Typed = Field(default=None, max_length=254)
    phone: Typed = Field(default=None, max_length=40)

    @field_validator("email")
    @classmethod
    def recoverable(cls, value: str | None) -> str | None:
        if not value:
            return None
        Mailbox.normalize(value)
        return with_dots(value)

    @field_validator("phone")
    @classmethod
    def reachable(cls, value: str | None) -> str | None:
        if value and cash_phone(value) is None:
            raise ValueError("Enter one phone number")
        return value or None


class CounterQuote(BaseModel):
    total_minor: int
    discount_minor: int
    discounts: list[AppliedCode]
    # The price of one piece now; the cart on the page may hold an older one.
    units: dict[str, int]


def price_cart(
    db: Database, store_id: int, data: CounterCart, checkout_id: UUID, *, sale: bool
) -> tuple[
    QuoteRequest, CartView, CheckoutOffer, dict[tuple[int, int, str], Inventory]
]:
    """The price by the rules of a web cash pickup at this store, from its own stock."""
    terms = QuoteRequest(
        checkout_id=checkout_id,
        revision=1,
        locale=data.locale,
        payment_method="cash_pickup",
        pickup_store_id=store_id,
        discount_codes=data.discount_codes,
    )
    # Locked in the order of the web checkout: discounts, variants, stock.
    discounts = load_discounts(db, terms.discount_codes)
    quantities = {line.sku: line.quantity for line in data.lines}
    ids = {
        sku: variant_id
        for sku, variant_id in db.execute(
            select(Variant.sku, Variant.id).where(Variant.sku.in_(quantities))
        )
    }
    for sku in quantities:
        if sku not in ids:
            raise HTTPException(404, detail={"code": "unknown_sku", "sku": sku})
    inventory = {}
    if sale:
        lock_variants(db, set(ids.values()))
        inventory = lock_inventory(db, set(ids.values()))
    vi, en = aliased(ProductTranslation), aliased(ProductTranslation)
    rows = db.execute(
        select(Variant, Product, Inventory, sellable_quantity(), vi.name, en.name)
        .join(Product, Product.id == Variant.product_id)
        .outerjoin(vi, (vi.product_id == Product.id) & (vi.locale == "vi"))
        .outerjoin(en, (en.product_id == Product.id) & (en.locale == "en"))
        .outerjoin(
            Inventory,
            (Inventory.variant_id == Variant.id) & (Inventory.store_id == store_id),
        )
        .where(Variant.id.in_(ids.values()))
        .order_by(Variant.sku, Inventory.lot)
        .execution_options(populate_existing=True)
    )
    now = database_time(db)
    cart = CartView(
        checkout_id=checkout_id,
        revision=1,
        server_time=now,
        lines=goods_view((quantities[row[0].sku], *row) for row in rows.tuples()),
    )
    offer = quote_view(terms, cart, None, [], [], discounts, now, [])
    return terms, cart, offer, inventory


@router.get("/counter/{store_id}/quote")
def quote(
    store_id: StoreId,
    data: Annotated[CounterPrice, Query()],
    request: Request,
    response: Response,
    db: Database,
) -> CounterQuote:
    response.headers["Cache-Control"] = "no-store"
    with db.begin():
        require_store(staff_user(request, db), store_id)
        _, _, offer, _ = price_cart(db, store_id, data.cart(), uuid4(), sale=False)
        return CounterQuote(
            total_minor=offer.total_minor,
            discount_minor=offer.discount_minor,
            discounts=offer.discounts,
            units={item.sku: item.unit_minor for item in offer.allocations},
        )


class CounterSold(BaseModel):
    order_id: UUID
    total_minor: int
    received_minor: int
    change_minor: int


def buyer_of(actor: User, key: str) -> UUID:
    """The buyer is a guest of one sale, named by the clerk and the key of the cart."""
    return uuid5(actor.id, f"counter:{key}")


def sold_view(order: Order, received: int) -> CounterSold:
    return CounterSold(
        order_id=order.id,
        total_minor=order.total_minor,
        received_minor=received,
        change_minor=received - order.total_minor,
    )


def desk_order(
    db: Database,
    actor: User,
    shift: TillShift,
    buyer: UUID,
    request: tuple[str, str],
    priced: tuple[QuoteRequest, CartView, CheckoutOffer],
    contact: dict[str, str],
    received: int,
) -> Order:
    """An order paid in cash and collected at once; it moves no stock."""
    terms, cart, offer = priced
    checkout_id, now = cart.checkout_id, cart.server_time
    customer = db.get(User, buyer)
    if customer is None and db.get(GuestSession, buyer) is None:
        # Nobody holds this token: the buyer reaches the order by email or not at all.
        db.add(
            GuestSession(
                id=buyer,
                token_hash=token_hash(secrets.token_urlsafe(32)),
                expires_at=now,
            )
        )
        db.flush()
    owner = {"user_id": buyer} if customer else {"guest_id": buyer}
    db.add(Checkout(id=checkout_id, **owner, is_current=False))
    db.flush()
    saved = Quote(checkout_id=checkout_id, cart_revision=1, expires_at=now, snapshot={})
    db.add(saved)
    db.flush()
    saved.snapshot = {
        "principal": str(buyer),
        "request": terms.model_dump(mode="json"),
        "cart": cart.model_dump(mode="json"),
        "quote": QuoteView(
            **offer.model_dump(), quote_id=saved.id, expires_at=now
        ).model_dump(mode="json"),
        "stock_lots": [item.lot_quantities() for item in offer.allocations],
        "fit_pairs": {},
        "slot_window": None,
    }
    variant_ids = {item.variant_id for item in cart.lines}
    order = Order(
        checkout_id=checkout_id,
        quote_id=saved.id,
        principal=buyer,
        request_key=request[0],
        request_digest=request[1],
        state="kept",
        deadline=now,
        currency=offer.currency,
        total_minor=offer.total_minor,
        snapshot={
            **saved.snapshot,
            "reserved_at": now.isoformat(),
            **({"contact": contact} if contact else {}),
            "warranties": {
                sku: [row.model_dump(mode="json") for row in rows]
                for sku, rows in variant_terms(db, variant_ids).items()
            },
        },
    )
    db.add(order)
    db.flush()
    payment = Payment(
        order_id=order.id,
        currency=offer.currency,
        expected_minor=offer.total_minor,
        method="cash_pickup",
        state="cash_due",
    )
    db.add(payment)
    db.add(Appointment(order_id=order.id, slot_id=shift.slot_id, state="collected"))
    snapshot_fulfilment(db, order, cart, offer, terms.locale)
    confirm_cash(db, order, payment, offer.total_minor)
    record(
        db,
        order,
        "collect",
        actor.id,
        now,
        details={
            "store_id": shift.store_id,
            "amount_minor": offer.total_minor,
            "received_minor": received,
        },
    )
    return order


@router.post("/counter/{store_id}/sales", status_code=201, dependencies=mutation)
def sell(
    store_id: StoreId,
    data: CounterOrder,
    request: Request,
    response: Response,
    db: Database,
    key: IdempotencyKey,
) -> CounterSold:
    response.headers["Cache-Control"] = "no-store"
    with db.begin():
        require_store(staff_user(request, db), store_id)
    # Unpaid orders past their time give their stock back first.
    expire_due(db.get_bind())
    with db.begin():
        # Locks the clerk, so two presses of one clerk come one after the other.
        actor = staff_user(request, db)
        require_store(actor, store_id)
        buyer = buyer_of(actor, key)
        digest = hashlib.sha256(f"{store_id}{data.model_dump_json()}".encode())
        prior = db.scalar(select(Order).where(Order.principal == buyer))
        if prior is not None:
            if prior.request_digest != digest.hexdigest():
                raise conflict("counter_sale_recorded", order_id=str(prior.id))
            return sold_view(prior, data.received_minor)
        shift = hold_till(db, store_id)
        if shift is None:
            raise conflict("till_closed")
        checkout_id = uuid4()
        terms, cart, offer, inventory = price_cart(
            db, store_id, data, checkout_id, sale=True
        )
        if offer.total_minor != data.total_minor:
            raise conflict("counter_price_changed", total_minor=offer.total_minor)
        if data.received_minor < offer.total_minor:
            raise conflict("cash_short", total_minor=offer.total_minor)
        contact = data.model_dump(include={"name", "email", "phone"})
        order = desk_order(
            db,
            actor,
            shift,
            buyer,
            (key, digest.hexdigest()),
            (terms, cart, offer),
            {field: value for field, value in contact.items() if value},
            data.received_minor,
        )
        counts: Counter[tuple[int, int, str]] = Counter()
        for part in offer.allocations:
            assert part.variant_id is not None
            for lot, quantity in part.lot_quantities().items():
                counts[part.store_id, part.variant_id, lot] += quantity
        for stock_key, quantity in sorted(counts.items()):
            move(db, order, inventory[stock_key], "consume", -quantity, 0)
        if data.email:
            queue_confirmation(db, order)
        audit_change(
            db,
            actor.id,
            "counter.sale",
            subject_id=order.id,
            store_id=store_id,
            order_id=order.id,
            changes={"total_vnd": [offer.total_minor]},
        )
        return sold_view(order, data.received_minor)


@router.get("/counter/{store_id}/sales/{key}")
def find_sale(
    store_id: StoreId,
    key: Annotated[str, Path(min_length=1, max_length=128)],
    request: Request,
    response: Response,
    db: Database,
) -> CounterSold:
    """Whether a sale was recorded, for a clerk who never got the answer."""
    response.headers["Cache-Control"] = "no-store"
    with db.begin():
        # The clerk's lock: a sale of theirs that is still running ends first.
        actor = staff_user(request, db)
        require_store(actor, store_id)
        order = db.scalar(select(Order).where(Order.principal == buyer_of(actor, key)))
        sale = counter_sale(db, order.id) if order is not None else None
        if order is None or sale is None or sale.details is None:
            raise HTTPException(404, detail={"code": "sale_not_found"})
        return sold_view(order, sale.details["received_minor"])


class ReceiptLine(BaseModel):
    name: str
    sku: str
    options: dict[str, str]
    quantity: int
    # None when a repair quoted one sum for several parts that does not divide.
    unit_minor: int | None
    total_minor: int


class Receipt(CounterSold):
    store_id: int
    store_name_vi: str
    store_name_en: str
    sold_at: datetime
    # Set when the order paid for a repair.
    repair_visit: UUID | None
    lines: list[ReceiptLine]
    discount_minor: int
    discount_codes: list[str]


@router.get("/orders/{order_id}/receipt")
def receipt(
    order_id: UUID, request: Request, response: Response, db: Database
) -> Receipt:
    """What was sold, as often as it is printed; a later return or exchange does not change it."""
    response.headers["Cache-Control"] = "no-store"
    with db.begin():
        actor = staff_user(request, db)
        query = select(Order).where(Order.id == order_id)
        if actor.store_id is not None:
            query = query.where(order_scope(actor.store_id))
        order = db.scalar(query)
        sale = counter_sale(db, order_id) if order is not None else None
        if order is None or sale is None:
            raise HTTPException(404, detail={"code": "receipt_not_found"})
        facts: dict[str, Any] = sale.details or {}
        store = db.get_one(Store, facts["store_id"])
        offer = QuoteView.model_validate(order.snapshot["quote"])
        # An exchange adds to the lines of the order: what was paid for is in the offer.
        lines = {
            line.sku: line
            for line in db.scalars(
                select(OrderLine).where(OrderLine.order_id == order.id)
            )
        }
        repair = order_repair(db, order.id)
        return Receipt(
            **sold_view(order, facts["received_minor"]).model_dump(),
            store_id=store.id,
            store_name_vi=store.name_vi,
            store_name_en=store.name_en,
            sold_at=sale.recorded_at,
            lines=[
                ReceiptLine(
                    name=lines[item.sku].name,
                    sku=item.sku,
                    options=lines[item.sku].options,
                    quantity=item.quantity,
                    unit_minor=item.unit_minor,
                    total_minor=item.quantity * item.unit_minor,
                )
                for item in offer.allocations
            ]
            or [
                ReceiptLine(
                    name=line.description,
                    sku="",
                    options={},
                    quantity=line.quantity,
                    unit_minor=None
                    if line.amount_vnd % line.quantity
                    else line.amount_vnd // line.quantity,
                    total_minor=line.amount_vnd,
                )
                for line in (repair.lines if repair else [])
            ],
            repair_visit=repair.visit_id if repair else None,
            discount_minor=offer.discount_minor,
            discount_codes=[row.code for row in offer.discounts],
        )
