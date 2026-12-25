"""Add-ons beside the cart, and the customer's own block on the home page.

Both only count past orders and read recorded facts; no model is asked. An answer
never holds a count or a name from another customer's order.
"""

from collections import Counter, defaultdict
from collections.abc import Iterable, Iterator
from datetime import datetime
from time import monotonic
from typing import Literal, NamedTuple
from uuid import UUID

from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BaseModel
from sqlalchemy import ColumnElement, func, select, true
from sqlalchemy.orm import Session

from tori.account_mail import is_demo_activity
from tori.account_security import lock_account
from tori.after_sale import bike_units, first_service
from tori.catalogue import BikeCard, Language, every_card
from tori.checkout import active_checkout, cart_full
from tori.db import Database
from tori.fulfilment import mutation, staff_user
from tori.handover import available, owned_orders, returning
from tori.hardware_fit import Check
from tori.models import (
    CartLine,
    Inventory,
    Order,
    OrderClaim,
    OrderLine,
    OrderUnit,
    Product,
    ProductTranslation,
    User,
    Variant,
)
from tori.order_access import customer
from tori.rates import database_time
from tori.spec_fit import fit_with_specification, placement
from tori.staff_desk import order_scope

router = APIRouter()
# A category means one thing only with its kind: "road" is a bike and a helmet.
Group = tuple[str, str]
shown = 3
# Fewer different buyers than this is somebody's habit, not a pattern.
enough_buyers = 3
# "Often bought with" needs one order in ten.
often = 0.1
# shortcut: the newest orders are counted in the API process; keep the counts in a
# table once the shop has more orders than this.
newest_orders = 2000
# How long one count serves everybody.
keep_seconds = 300.0
# The plain rule while the orders say too little. None: the helmet for the bike.
basics: tuple[Group | None, ...] = (
    None,
    ("accessory", "lock"),
    ("accessory", "light-set"),
    ("tool", "floor-pump"),
)


def need(group: Group) -> Group:
    """A grown-up needs one helmet, for the road or not."""
    return ("helmet", "adult") if group == ("helmet", "road") else group


class Basket(NamedTuple):
    buyer: UUID
    # Each product the buyer kept, with its group.
    goods: dict[int, Group]
    demo: bool


class Learned:
    """Which groups are bought together, and which products sell best."""

    def __init__(self, baskets: Iterable[Basket]) -> None:
        self.orders = 0
        self.product_buyers: defaultdict[int, set[UUID]] = defaultdict(set)
        self.groups: Counter[Group] = Counter()
        self.pairs: Counter[tuple[Group, Group]] = Counter()
        self.buyers: defaultdict[tuple[Group, Group], set[UUID]] = defaultdict(set)
        # Pairs that demonstration orders helped to find.
        self.demo: set[tuple[Group, Group]] = set()
        for basket in baskets:
            self.orders += 1
            for product in basket.goods:
                self.product_buyers[product].add(basket.buyer)
            groups = set(basket.goods.values())
            self.groups.update(groups)
            for pair in ((a, b) for a in groups for b in groups if a != b):
                self.pairs[pair] += 1
                self.buyers[pair].add(basket.buyer)
                if basket.demo:
                    self.demo.add(pair)

    def rank(self, product: int) -> int:
        """How many people bought it; 0 while that would tell of one or two of them."""
        buyers = len(self.product_buyers.get(product, ()))
        return buyers if buyers >= enough_buyers else 0

    def bought_with(self, have: Iterable[Group]) -> list[tuple[Group, Group]]:
        """Groups to add to these, the likeliest first, each with the one it goes with."""
        have = list(have)
        best: dict[Group, tuple[float, Group]] = {}
        for (group, other), together in self.pairs.items():
            if group not in have or other in have or other[0] == "bike":
                continue
            share = together / self.groups[group]
            if (
                share >= often
                and share > self.groups[other] / self.orders
                and len(self.buyers[group, other]) >= enough_buyers
            ):
                best[other] = max(best.get(other, (0.0, group)), (share, group))
        ranked = sorted(best.items(), key=lambda item: (-item[1][0], item[0]))
        return [(other, group) for other, (_, group) in ranked]


def past_baskets(
    db: Session,
    buyer: UUID | None = None,
    scope: ColumnElement[bool] | None = None,
) -> dict[UUID, Basket]:
    """The newest orders, or one buyer's, without the items given or going back."""
    owner = func.coalesce(OrderClaim.user_id, Order.principal)
    newest = (
        select(
            Order.id,
            owner.label("buyer"),
            Order.snapshot["contact"]["email"].astext.label("email"),
        )
        .outerjoin(OrderClaim)
        .where(
            Order.state == "kept",
            true() if buyer is None else owner == buyer,
            true() if scope is None else scope,
        )
        .order_by(Order.deadline.desc(), Order.id)
        .limit(newest_orders)
        .subquery()
    )
    baskets: dict[UUID, Basket] = {}
    # A guest is somebody new in each browser, but writes the same address.
    people: dict[str, UUID] = {}
    for order_id, who, email, product_id, kind, category in db.execute(
        select(newest, Product.id, Product.kind, Product.category)
        .join(OrderLine, OrderLine.order_id == newest.c.id)
        .join(Variant, Variant.id == OrderLine.variant_id)
        .join(Product, Product.id == Variant.product_id)
        .where(
            select(OrderUnit.id)
            .where(
                OrderUnit.line_id == OrderLine.id,
                OrderUnit.disposition == "active",
                ~returning(OrderUnit.id),
            )
            .exists()
        )
        .distinct()
    ):
        address = (email or "").lower()
        person = people.setdefault(address, who) if address else who
        basket = baskets.setdefault(
            order_id, Basket(person, {}, is_demo_activity(address))
        )
        basket.goods[product_id] = (kind, category)
    return baskets


kept: tuple[float, Learned] | None = None


def learn(db: Session) -> Learned:
    global kept
    if kept is None or monotonic() - kept[0] >= keep_seconds:
        kept = monotonic(), Learned(past_baskets(db).values())
    return kept[1]


class HostBike(NamedTuple):
    name: str
    category: str
    variant: Variant
    # Of the customer's own bike, or of each one in stock.
    lots: list[str]


class Good(NamedTuple):
    product: Product
    card: BikeCard
    # Each variant and lot that can be sold now.
    stock: list[tuple[Variant, str]]
    # Sizes and colours on the product page, those sold out too.
    choices: int


class Suggestion(BaseModel):
    card: BikeCard
    # None while the customer still has to choose a size or a colour.
    sku: str | None
    reason: Literal["bought_together", "fits_bike", "basic"]
    # Demonstration orders helped to find that these are bought together.
    demo: bool
    # No recorded weight: with it in the cart nothing can be delivered.
    pickup_only: bool
    # The customer's own item that it goes with.
    because: str | None
    # Their bike it fits, for an item that is mounted on one.
    bike: str | None


class DueService(BaseModel):
    order_id: UUID
    bike: str
    until: datetime


class PersonalHome(BaseModel):
    on: bool
    gear: list[Suggestion]
    services: list[DueService]


def sellable(
    db: Session, product_ids: Iterable[int]
) -> dict[int, list[tuple[Variant, str]]]:
    found: dict[int, list[tuple[Variant, str]]] = defaultdict(list)
    for variant, lot in db.execute(
        select(Variant, Inventory.lot)
        .join(Inventory, Inventory.variant_id == Variant.id)
        .where(
            Variant.product_id.in_(product_ids),
            Variant.archived.is_(False),
            Variant.price_vnd.is_not(None),
            Inventory.on_hand > Inventory.held,
        )
        .distinct()
        .order_by(Variant.sku, Inventory.lot)
    ):
        found[variant.product_id].append((variant, lot))
    return found


def shelf(db: Session, locale: Language) -> dict[Group, list[Good]]:
    """Everything but bikes that can be bought now."""
    cards = {
        card.slug: card
        for card in every_card(db, locale, in_stock=True)
        if card.kind != "bike"
    }
    products = list(db.scalars(select(Product).where(Product.slug.in_(cards))))
    ids = [product.id for product in products]
    stock = sellable(db, ids)
    choices = Counter(
        db.scalars(
            select(Variant.product_id).where(
                Variant.product_id.in_(ids), Variant.archived.is_(False)
            )
        )
    )
    goods: dict[Group, list[Good]] = defaultdict(list)
    for product in products:
        if stock[product.id]:
            goods[product.kind, product.category].append(
                Good(
                    product,
                    cards[product.slug],
                    stock[product.id],
                    choices[product.id],
                )
            )
    return goods


def fits(db: Session, bike: HostBike, good: Good) -> bool:
    """By the shop's rules, whichever variant and lot the customer gets."""
    placed = placement(good.product)
    assert placed is not None
    host_lots: list[str | None] = [*bike.lots] or [None]
    return all(
        fit_with_specification(
            db,
            Check(
                host_sku=bike.variant.sku,
                attachment_sku=variant.sku,
                interface=placed[1],
                host_lot=host_lot,
                attachment_lot=lot,
            ),
            bike.variant,
            variant,
        ).result
        in ("fits", "fits_by_specification")
        for host_lot in host_lots
        for variant, lot in good.stock
    )


class Wanted(NamedTuple):
    group: Group
    reason: Literal["bought_together", "fits_bike", "basic"]
    because: str | None = None
    demo: bool = False


def suggest(
    db: Session,
    goods: dict[Group, list[Good]],
    learned: Learned,
    bikes: list[HostBike],
    wanted: Iterable[Wanted],
) -> list[Suggestion]:
    """The best-selling item of each wanted group that is in stock and fits."""
    found: dict[Group, Suggestion] = {}
    child = any(bike.category == "kids" for bike in bikes)
    for group, reason, because, demo in wanted:
        if need(group) in map(need, found):
            continue
        # A pair from parents' orders says nothing about somebody without a child's bike.
        if group == ("helmet", "kids") and not child:
            continue
        for good in sorted(
            goods.get(group, []),
            key=lambda good: (
                -learned.rank(good.product.id),
                good.card.from_price_vnd or 0,
                good.card.slug,
            ),
        ):
            bike = None
            if placement(good.product):
                bike = next((bike for bike in bikes if fits(db, bike, good)), None)
                if bike is None:
                    continue
            found[group] = Suggestion(
                card=good.card,
                sku=good.stock[0][0].sku if good.choices == 1 else None,
                reason=reason,
                demo=demo,
                pickup_only=all(
                    variant.weight_grams is None for variant, _ in good.stock
                ),
                because=because,
                bike=bike.name if bike else None,
            )
            break
        if len(found) == shown:
            break
    return list(found.values())


def together(learned: Learned, have: dict[Group, str]) -> Iterator[Wanted]:
    met = {need(group) for group in have}
    for group, own in learned.bought_with(have):
        if need(group) not in met:
            yield Wanted(
                group, "bought_together", have[own], (own, group) in learned.demo
            )


def plain(have: Iterable[Group], bikes: list[HostBike]) -> Iterator[Wanted]:
    kinds = {bike.category for bike in bikes}
    size = "kids" if kinds == {"kids"} else "road" if kinds == {"road"} else "adult"
    taken = {("helmet", "") if kind == "helmet" else (kind, of) for kind, of in have}
    for group in basics:
        if group is None and ("helmet", "") not in taken:
            yield Wanted(("helmet", size), "basic")
        elif group is not None and group not in taken:
            yield Wanted(group, "basic")


class OwnBike(NamedTuple):
    order: Order
    unit: OrderUnit
    line: OrderLine


def own_bikes(db: Session, user_id: UUID) -> list[OwnBike]:
    """The bikes the customer has received and is not giving back."""
    return [
        OwnBike(order, unit, line)
        for order in db.scalars(owned_orders(user_id))
        for unit, line in bike_units(db, order)
        if available(db, order, unit)
    ]


def host(db: Session, own: OwnBike) -> HostBike:
    variant = db.get_one(Variant, own.line.variant_id)
    product = db.get_one(Product, variant.product_id)
    return HostBike(own.line.name, product.category, variant, [own.unit.lot])


def names(db: Session, locale: Language, product_ids: Iterable[int]) -> dict[int, str]:
    return dict(
        db.execute(
            select(ProductTranslation.product_id, ProductTranslation.name).where(
                ProductTranslation.product_id.in_(product_ids),
                ProductTranslation.locale == locale,
            )
        )
        .tuples()
        .all()
    )


@router.get("/cart/addons")
def cart_addons(
    request: Request, response: Response, db: Database, locale: Language = "vi"
) -> list[Suggestion]:
    response.headers["Cache-Control"] = "no-store"
    with db.begin():
        try:
            checkout = active_checkout(request, response, db, create=False)
        except HTTPException as error:
            if error.status_code != 404:
                raise
            return []
        owner = checkout.user_id
        personal = owner is not None and db.get_one(User, owner).personal_home
        lines = list(
            db.execute(
                select(Variant, Product, CartLine.bike_unit_id)
                .join(CartLine, CartLine.variant_id == Variant.id)
                .join(Product, Product.id == Variant.product_id)
                .where(CartLine.checkout_id == checkout.id)
                .order_by(Variant.sku)
            ).tuples()
        )
        if not lines or cart_full(db, checkout.id):
            return []
    # A new transaction: counting orders must not keep the cart locked.
    called = names(db, locale, [product.id for _, product, _ in lines])
    in_cart = [(variant, row) for variant, row, _ in lines if row.kind == "bike"]
    if in_cart:
        lots = sellable(db, [product.id for _, product in in_cart])
        bikes = [
            HostBike(
                called.get(product.id, product.slug),
                product.category,
                variant,
                [lot for other, lot in lots[product.id] if other.id == variant.id],
            )
            for variant, product in in_cart
        ]
    else:
        chosen = {unit_id for *_, unit_id in lines if unit_id}
        bikes = [
            host(db, own)
            # Switched off, only a bike the customer chose for an item in this cart.
            for own in (own_bikes(db, owner) if owner and (personal or chosen) else [])
            if not chosen or own.unit.id in chosen
        ]
    have = {
        (product.kind, product.category): called.get(product.id, product.slug)
        for _, product, _ in lines
    }
    learned = learn(db)
    wanted = [*together(learned, have), *plain(have, bikes)]
    return suggest(db, shelf(db, locale), learned, bikes, wanted)


@router.get("/me/home")
def personal_home(
    request: Request, db: Database, locale: Language = "vi"
) -> PersonalHome:
    """Empty for a visitor: the home page asks before it knows who is there."""
    nothing = PersonalHome(on=False, gear=[], services=[])
    with db.begin():
        try:
            user = customer(request, db)
        except HTTPException:
            return nothing
        if not user.personal_home:
            return nothing
        user_id = user.id
    now = database_time(db)
    owned = own_bikes(db, user_id)
    services = [
        DueService(order_id=own.order.id, bike=own.line.name, until=free.until)
        for own in owned
        if (free := first_service(db, own.order, own.unit, own.line, now)).can_book
        and free.until
    ]
    have = {
        group: product_id
        for basket in past_baskets(db, user_id).values()
        for product_id, group in basket.goods.items()
    }
    if not have:
        return PersonalHome(on=True, gear=[], services=[])
    learned = learn(db)
    called = names(db, locale, have.values())
    bikes = [host(db, own) for own in owned]
    goods = shelf(db, locale)
    mounted: list[Wanted] = [
        Wanted(group, "fits_bike")
        for group in sorted(goods, key=lambda group: (-learned.groups[group], group))
        if bikes and group not in have and placement(goods[group][0].product)
    ]
    wanted = [
        *mounted,
        *together(learned, {group: called.get(have[group], "") for group in have}),
    ]
    return PersonalHome(
        on=True,
        gear=suggest(db, goods, learned, bikes, wanted),
        services=sorted(services, key=lambda service: service.until)[:shown],
    )


class HomeChoice(BaseModel):
    on: bool


@router.put("/me/home", status_code=204, dependencies=mutation)
def choose_personal_home(data: HomeChoice, request: Request, db: Database) -> Response:
    with db.begin():
        lock_account(request, db).personal_home = data.on
    return Response(status_code=204)


class LearnedFrom(BaseModel):
    orders: int
    demo_orders: int


@router.get("/admin/suggestions")
def learned_from(request: Request, response: Response, db: Database) -> LearnedFrom:
    """How many orders teach the add-ons, for store staff those of their store."""
    response.headers["Cache-Control"] = "no-store"
    with db.begin():
        store = staff_user(request, db).store_id
        baskets = past_baskets(
            db, scope=None if store is None else order_scope(store)
        ).values()
        return LearnedFrom(
            orders=len(baskets), demo_orders=sum(basket.demo for basket in baskets)
        )
