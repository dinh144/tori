"""Random sequences of buying, paying, handing over, returning and refunding.

After every step the money, points and stock of all orders must still add up. One seed is
one story, and CI tells a few. To search longer, give a range of seeds:

    TORI_MONEY_SEEDS=1000-1499 uv run --locked pytest tests/test_money_steps.py -n 4

A failure prints its seed and the steps of its story; that seed alone tells it again.

What an order must cost, give back and earn is worked out here from the prices and rules
of the story, never with the functions of the shop.
"""

import os
import socket
from collections import Counter
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal
from fractions import Fraction
from random import Random
from typing import Any
from uuid import UUID, uuid4

import pytest
import test_checkout
from fastapi.testclient import TestClient
from httpx2 import Response as HTTPResponse
from sqlalchemy import select, update
from sqlalchemy.orm import Session
from test_after_sale import soon_day
from test_cash import cash_headers, delivery_zone, sign_in
from test_checkout import (
    add_code,
    headers,
    make_overdue,
    origin,
    pickup_slot,
    staff_login,
)
from test_rewards import grant, publish, rewriting

from tori.db import database_engine
from tori.main import app
from tori.models import (
    Appointment,
    Bike,
    Booking,
    CaptureDecision,
    DeliveryCoverage,
    DeskStockMovement,
    DiscountPolicy,
    ExchangeRate,
    Hold,
    HoldLine,
    Inventory,
    Order,
    OrderHistory,
    OrderLine,
    OrderUnit,
    Payment,
    Product,
    ProductFinish,
    Refund,
    RefundUnit,
    ReturnClaim,
    RewardEntry,
    Service,
    Shipment,
    StockMovement,
    Store,
    TradeIn,
    Transfer,
    User,
    Variant,
)
from tori.orders import close_without_capture, decide_capture, expire_due, locked_order
from tori.rates import database_time, local_time
from tori.refunds import ChargeSnapshot, ProviderRefund, RefundStatus, submit_refund
from tori.rewards import balance, lots, sync_rewards
from tori.size_exchange import expire_exchanges

pytestmark = test_checkout.pytestmark
first, last = os.environ.get("TORI_MONEY_SEEDS", "1-8").split("-")
start_stock = 4
ends = ("reject", "withdraw")
bike_price, part_price, delivery_price = 6_500_125, 333_337, 100_000
deposit_price = 120_158_574
vnd_per_usd = Fraction("26123.5")
most_by_card = 99_999_999
# How often each step comes: most of them go on with what has begun.
weights = {
    "buy": 5,
    "go on": 9,
    "ask return": 3,
    "return": 5,
    "send refunds": 1,
    "days pass": 1,
    "cancel": 1,
    "give up": 1,
    "parcel": 2,
    "pick up": 1,
    "move": 1,
    "pay": 1,
    "visit": 2,
    "terms": 1,
    "shelf": 1,
}


# What the shop may refuse, because these steps are random. Any other refusal is a fault
# of the shop, or a new rule that belongs in this list.
refusals = {
    "ask exchange: exchange_out_of_stock",
    "ask exchange: exchange_price_differs",
    "ask exchange: return_already_requested",
    "ask exchange: return_window_unavailable",
    "ask return: return_already_requested",
    "ask return: return_window_unavailable",
    "book pickup: order_not_accepted",
    "book pickup: pickup_not_ready",
    "cancel: order_not_accepted",
    "cancel: pickup_not_cancellable",
    "cancel: shipment_not_cancellable",
    "cart: stock_unavailable",
    "collect: cash_confirmation_required",
    "collect: pickup_not_ready",
    "deliver: order_not_accepted",
    "deliver: shipment_not_deliverable",
    "dispatch: order_not_accepted",
    "dispatch: shipment_not_dispatchable",
    "old bike refused: pickup_not_ready",
    "order: payment_unresolved",
    "parcel absent: order_not_accepted",
    "parcel absent: shipment_not_deliverable",
    "parcel refuse: order_not_accepted",
    "parcel refuse: shipment_not_deliverable",
    "parcel return: parcel_return_unavailable",
    "quote: cash_ineligible",
    "quote: cash_item_limit",
    "quote: charge_above_maximum",
    "quote: charge_below_minimum",
    "quote: deposit_item_limit",
    "quote: reward_above_maximum",
    "quote: stock_unavailable",
    "quote: trade_in_needs_bike",
    "quote: trade_in_pickup_only",
    "return reject: return_transition_unavailable",
    "return settle: return_transition_unavailable",
    "return settle: voluntary_return_unavailable",
    "shelf: stock_outside_bounds",
    "transfer dispatch: order_not_accepted",
    "transfer receive: order_not_accepted",
    "transfer receive: transfer_not_receivable",
    "visit cancel: booking_not_cancellable",
    "visit check-in: booking_not_confirmed",
    "visit complete: booking_not_checked_in",
    "visit correct: booking_correction_unavailable",
    "visit no-show: booking_no_show_unavailable",
    "withdraw: return_transition_unavailable",
}


@dataclass
class Deal:
    """What one order must come to."""

    goods: int
    saving: int
    on_bikes: bool
    fee: int
    services: int
    deposit: int
    points: int
    earn_vnd: int
    english: bool

    @property
    def total(self) -> int:
        return self.goods - self.saving + self.fee + self.services


def rounded(amount: Fraction) -> int:
    return int(amount + Fraction(1, 2))


def charged(vnd: int, english: bool) -> int:
    """VND, or cents of at least one for anything that has a price."""
    return max(int(vnd > 0), rounded(vnd * 100 / vnd_per_usd)) if english else vnd


class Provider:
    """The card company: it never pays back more than it took."""

    def __init__(self) -> None:
        self.refunds: dict[str, ProviderRefund] = {}
        self.intents: dict[str, str] = {}
        self.answer: RefundStatus = "succeeded"

    def check_charge(self, intent_id: str) -> ChargeSnapshot:
        with Session(database_engine()) as db:
            capture = db.get_one(CaptureDecision, intent_id)
            return ChargeSnapshot(
                intent_id,
                db.get_one(Order, capture.order_id).currency,
                capture.amount_minor,
                False,
                tuple(
                    row
                    for key, row in self.refunds.items()
                    if self.intents[key] == intent_id
                ),
            )

    def submit(self, intent_id: str, amount_minor: int, key: str) -> ProviderRefund:
        self.intents[key] = intent_id
        made = ProviderRefund(f"re_{key}", key, amount_minor, self.answer)
        return self.refunds.setdefault(key, made)


class Shop:
    def __init__(self) -> None:
        self.orders: list[UUID] = []
        self.name = f"b{uuid4().hex[1:]}"
        self.buyer = TestClient(app, base_url=origin, client=(self.name, 5000))
        self.admin = TestClient(app, base_url=origin, client=(f"a{self.name}", 5000))
        staff_login(self.admin, None)
        sign_in(self.buyer, email=f"{self.name}@example.test")
        self.provider = Provider()
        self.done: Counter[str] = Counter()
        self.may_refuse = True
        self.deals: dict[UUID, Deal] = {}
        self.prices = [bike_price, bike_price, part_price]
        # What the staff of this story found: goods that must not be sold again.
        self.damaged: set[UUID] = set()
        with Session(database_engine()) as db, db.begin():
            self.user = db.scalars(
                select(User.id).where(User.email == f"{self.name}@example.test")
            ).one()
            self.cap = db.scalars(select(DiscountPolicy.cap_bps)).one()
            self.stores = list(db.scalars(select(Store.id).order_by(Store.id)))
            frame = Bike(slug=self.name, category="city", published=True)
            db.add(frame)
            db.flush()
            bike = Product(
                slug=self.name, bike_id=frame.id, category="city", kind="bike"
            )
            part = Product(slug=f"p{self.name}", category="city", kind="accessory")
            bike.lifecycle = part.lifecycle = "active"
            db.add_all([bike, part])
            db.flush()
            db.add(ProductFinish(product_id=bike.id, name="black"))
            db.flush()
            variants = [
                Variant(
                    product_id=bike.id,
                    bike_id=frame.id,
                    sku=f"{self.name}-{size}",
                    size=size,
                    finish="black",
                    options={"size": size, "finish": "black"},
                    price_vnd=bike_price,
                    weight_grams=5000,
                )
                for size in ("M", "L")
            ]
            variants.append(
                Variant(
                    product_id=part.id,
                    sku=f"{self.name}-part",
                    options={},
                    price_vnd=part_price,
                    weight_grams=300,
                )
            )
            db.add_all(variants)
            db.flush()
            self.skus = [row.sku for row in variants]
            self.variants = [row.id for row in variants]
            db.add_all(
                Inventory(store_id=store, variant_id=row.id, on_hand=start_stock)
                for store in self.stores
                for row in variants
            )
        delivery_zone(self.name, self.stores[0])
        with Session(database_engine()) as db, db.begin():
            db.add(
                DeliveryCoverage(
                    locality=self.name, store_id=self.stores[1], lead_days=2
                )
            )
        self.codes = [
            add_code(self.name, value=3_333),
            add_code(self.name, kind="fixed", value=77_777),
            add_code(self.name, value=10_000, stackable=False),
        ]
        self.workshop = soon_day(self.stores[0])
        self.publish(1_000, 100, 50)
        grant(self.name, 20_000)

    def close(self) -> None:
        self.buyer.close()
        self.admin.close()

    # What stands in the shop.

    def rows(self, model: Any) -> list[Any]:
        """In an order that one seed repeats: ids are random, places in time are not."""
        with Session(database_engine(), expire_on_commit=False) as db:
            found = db.scalars(select(model).where(model.order_id.in_(self.orders)))
            place = ("requested_at", "sku", "store_id", "source_store_id", "starts_at")
            # Two items sent back in one request have one time.
            items: list[UUID] = []
            if model is ReturnClaim:
                items += db.scalars(
                    select(OrderUnit.id)
                    .join(OrderLine)
                    .where(OrderLine.order_id.in_(self.orders))
                    .order_by(OrderLine.sku, OrderUnit.ordinal)
                )
            return sorted(
                found,
                key=lambda row: (
                    self.orders.index(row.order_id),
                    [getattr(row, name) for name in place if hasattr(row, name)],
                    items.index(row.unit_id) if items else 0,
                ),
            )

    def order(self, index: int, *states: str) -> Order | None:
        found = self.order_ids(*states)
        return self.order_by_id(found[index % len(found)]) if found else None

    def answered(self, step: str, response: HTTPResponse) -> bool:
        assert response.status_code < 500, response.text
        # A wrong request here would test nothing; the shop may refuse a step.
        assert response.status_code not in (400, 401, 403, 404, 405, 422), response.text
        result = "ok" if response.is_success else response.json()["detail"]["code"]
        self.done[f"{step}: {result}"] += 1
        assert response.is_success or (
            self.may_refuse and f"{step}: {result}" in refusals
        ), f"the shop refused: {step}: {response.text}"
        return response.is_success

    def desk(self, step: str, path: str, **data: object) -> bool:
        return self.answered(
            step,
            self.admin.post(
                f"/api/admin/orders/{path}",
                headers=cash_headers(uuid4().hex),
                json=data,
            ),
        )

    # The steps.

    def publish(self, earn: int, redeem: int, percent: int) -> None:
        self.earn, self.redeem, self.percent = earn, min(redeem, earn // 10), percent
        publish(
            self.admin,
            {
                "earn_vnd": earn,
                "redeem_vnd": self.redeem,
                "min_points": 1,
                "max_percent": percent,
                "max_vnd": 5_000_000,
                "expires_days": 30,
            },
        )

    def new_terms(
        self, earn: int, redeem: int, percent: int, cap: int, price: int, bikes: bool
    ) -> None:
        self.publish(earn, redeem, percent)
        self.cap = cap
        self.prices[slice(0, 2) if bikes else slice(2, 3)] = [price] * (1 + bikes)
        with Session(database_engine()) as db, db.begin():
            db.execute(update(DiscountPolicy).values(cap_bps=cap))
            # Both sizes keep one price, so that they can be exchanged.
            chosen = self.variants[:2] if bikes else self.variants[2:]
            db.execute(
                update(Variant)
                .where(Variant.id.in_(chosen))
                .values(price_vnd=price, revision=Variant.revision + 1)
            )

    def buy(
        self,
        bikes: int,
        parts: int,
        size: bool,
        way: str,
        english: bool,
        cash: bool,
        saving: str,
        share: int,
        service: bool,
        paid: bool,
    ) -> None:
        if not bikes + parts:
            return
        credit = 0
        cart = self.buyer.get("/api/cart").json()

        def version() -> dict[str, object]:
            return {"checkout_id": cart["checkout_id"], "revision": cart["revision"]}

        wanted = {self.skus[int(size)]: bikes, self.skus[2]: parts}
        for sku in self.skus:
            if quantity := wanted.get(sku):
                changed = self.buyer.put(
                    f"/api/cart/lines/{sku}",
                    headers=headers,
                    json={**version(), "quantity": quantity},
                )
            else:
                changed = self.buyer.delete(
                    f"/api/cart/lines/{sku}",
                    headers=headers,
                    params=version(),  # type: ignore[arg-type]
                )
            if not self.answered("cart", changed):
                return
            cart = changed.json()
        for row in cart["services"]:
            cart = self.buyer.request(
                "DELETE",
                f"/api/cart/services/{row['id']}",
                headers=headers,
                json=version(),
            ).json()
        if service:
            free = self.buyer.get(
                f"/api/workshop/availability?store_id={self.stores[0]}"
                f"&day={self.workshop}&service=quick-check"
            ).json()["starts_at"]
            if free:
                added = self.buyer.post(
                    "/api/cart/services",
                    headers=headers,
                    json={
                        **version(),
                        "service": "quick-check",
                        "store_id": self.stores[0],
                        "starts_at": free[0],
                        "goods_skus": [],
                    },
                )
                if self.answered("service", added):
                    cart = added.json()
        terms: dict[str, object] = {**version(), "locale": "en" if english else "vi"}
        if way == "delivery":
            terms |= {
                "delivery_locality": self.name,
                "delivery_address": "Test address",
            }
        else:
            store = self.stores[0]
            terms["pickup_store_id"] = store
            if way == "pickup":
                terms["pickup_slot_id"] = pickup_slot(store)
            # Empty shelves here make the goods come from the other store.
            self.fill_shelves(0 if way == "far" else start_stock)
        if saving == "points":
            points = self.buyer.get("/api/me/rewards").json()["balance"]
            if points > 0:
                terms["reward_points"] = max(1, points * share // 100)
        elif saving == "code":
            terms["discount_codes"] = self.codes[:1]
        elif saving == "codes":
            terms["discount_codes"] = self.codes[:2]
        elif saving == "all":
            terms["discount_codes"] = self.codes[2:]
        elif saving == "trade-in":
            credit = share * 100_003
            terms["trade_in_id"] = str(self.credit(credit))
        method = {}
        if cash:
            method = {
                "payment_method": "cash_delivery"
                if way == "delivery"
                else "cash_pickup"
            }
        quoted = self.buyer.post(
            "/api/quotes", headers=headers, json={**terms, **method}
        )
        if not self.answered("quote", quoted):
            return
        deal = self.deal(
            bikes, parts, way, english, cash, terms, credit, bool(cart["services"])
        )
        assert quoted.json()["total_minor"] == deal.total, "not the price of the goods"
        body = {
            **version(),
            **method,
            "quote_id": quoted.json()["quote_id"],
            "email": "buyer@example.test",
            "name": "Buyer",
            "phone": f"+1000123{uuid4().int % 10**8:08d}",
        }
        key = cash_headers(uuid4().hex)
        placed = self.buyer.post("/api/orders", headers=key, json=body)
        if self.answered("order", placed):
            # The lost answer: the same request again is the same order.
            again = self.buyer.post("/api/orders", headers=key, json=body)
            assert again.json()["order_id"] == placed.json()["order_id"]
            self.orders.append(UUID(placed.json()["order_id"]))
            self.deals[self.orders[-1]] = deal
            if paid and not cash:
                self.capture(UUID(placed.json()["order_id"]), "first")

    def deal(
        self,
        bikes: int,
        parts: int,
        way: str,
        english: bool,
        cash: bool,
        terms: dict[str, object],
        credit: int,
        service: bool,
    ) -> Deal:
        """The price by the rules of the shop as they are written for customers."""
        bike, part = self.prices[0], self.prices[2]
        goods_vnd = bikes * bike + parts * part
        # Cash, and goods above the limit of one charge, are in VND in either language.
        english = english and not cash and goods_vnd <= most_by_card
        on_bikes = bikes * charged(bike, english)
        goods = on_bikes + parts * charged(part, english)
        points = terms.get("reward_points", 0)
        assert isinstance(points, int)
        codes = terms.get("discount_codes")
        saving = 0
        if codes:
            left = Fraction(goods_vnd)
            if codes == self.codes[2:]:
                left = Fraction(0)
            else:
                left *= Fraction(10_000 - 3_333, 10_000)
                if codes == self.codes[:2]:
                    left = max(Fraction(0), left - 77_777)
            saved = min(rounded(goods_vnd - left), goods_vnd * self.cap // 10_000)
            saving = goods
            if saved < goods_vnd:
                saving = min(charged(saved, english), goods * self.cap // 10_000)
        elif points:
            saving = min(
                charged(points * self.redeem, english), goods * self.percent // 100
            )
        elif credit:
            saving = min(charged(credit, english), on_bikes)
        with Session(database_engine()) as db:
            visit = db.get_one(Service, "quick-check").price_vnd if service else 0
        deal = Deal(
            goods=goods,
            saving=saving,
            on_bikes=credit > 0,
            fee=charged(delivery_price, english) if way == "delivery" else 0,
            services=charged(visit, english),
            deposit=0,
            points=points,
            earn_vnd=self.earn,
            english=english,
        )
        whole = way != "pickup" or cash or english or service
        if deal.total > most_by_card and not whole:
            # A tenth, in whole thousands and never less than a tenth.
            deal.deposit = -(-deal.total // 10_000) * 1_000
        return deal

    def fill_shelves(self, free: int) -> None:
        with Session(database_engine()) as db:
            stocks = db.scalars(
                select(Inventory).where(
                    Inventory.store_id == self.stores[0],
                    Inventory.variant_id.in_(self.variants),
                )
            ).all()
        for stock in stocks:
            self.shelf(
                0,
                free + stock.held - stock.on_hand,
                self.variants.index(stock.variant_id),
            )

    def credit(self, amount: int) -> UUID:
        with Session(database_engine()) as db, db.begin():
            now = database_time(db)
            row = TradeIn(
                user_id=self.user,
                store_id=self.stores[0],
                request_key=uuid4().hex,
                bike="Old city bike",
                condition="Rides well",
                status="quoted",
                credit_vnd=amount,
                requested_at=now,
                updated_at=now,
            )
            db.add(row)
            db.flush()
            return row.id

    def capture(self, order_id: UUID, intent: str) -> None:
        with Session(database_engine()) as db, db.begin():
            payment = db.get_one(Payment, order_id)
            if payment.method != "card":
                return
            outcome = decide_capture(
                db,
                order_id,
                f"{intent}-{order_id}",
                payment.expected_minor,
                payment.currency,
            )
        self.done[f"capture {outcome}"] += 1

    def go_on(self, index: int, saleable: bool) -> None:
        """The usual next step of one order, so that long stories happen often."""
        order = self.order(index, "pending", "kept")
        if order is None:
            return
        if order.state == "pending":
            self.capture(order.id, "first")
            return
        for number, row in enumerate(self.rows(Transfer)):
            if row.order_id == order.id and row.status in ("allocated", "in_transit"):
                step = "dispatch" if row.status == "allocated" else "receive"
                self.move_between_stores(number, step)
                return
            if row.order_id == order.id and row.status == "arrived":
                with Session(database_engine()) as db:
                    if db.get(Appointment, order.id) is None:
                        self.move_between_stores(number, "book")
                        return
        for number, row in enumerate(self.rows(Shipment)):
            if row.order_id == order.id and row.status in (
                "preparing",
                "shipped",
                "returning",
            ):
                step = {"preparing": "dispatch", "shipped": "deliver"}.get(
                    row.status, "return"
                )
                self.parcel(number, step, saleable)
                return
        with Session(database_engine()) as db:
            appointment = db.get(Appointment, order.id)
        if appointment is not None and appointment.state == "booked":
            self.pick_up(self.order_ids("kept").index(order.id), "collect")
        elif self.open_claims():
            self.go_on_with_return(index, None, not saleable, "faulty")
        elif index % 2:
            self.ask_return(index, "change_of_mind", exchange=saleable, both=False)
        else:
            self.send_refunds("succeeded")

    def open_claims(self) -> list[ReturnClaim]:
        return [
            row
            for row in self.rows(ReturnClaim)
            if row.status in ("requested", "approved", "received")
        ]

    def order_ids(self, *states: str) -> list[UUID]:
        with Session(database_engine()) as db:
            found = set(
                db.scalars(
                    select(Order.id).where(
                        Order.id.in_(self.orders), Order.state.in_(states)
                    )
                )
            )
        return [order_id for order_id in self.orders if order_id in found]

    def pay(self, index: int, intent: str) -> None:
        """A card payment, also a second one or one that comes too late."""
        order = self.order(index, "pending", "checking", "kept", "closed")
        if order is not None and order.total_minor:
            self.capture(order.id, intent)

    def give_up(self, index: int, how: str) -> None:
        order = self.order(index, "pending", "checking", "kept")
        if order is None:
            return
        if how == "overdue":
            make_overdue(order.id)
            expire_due(database_engine(), limit=None)
        else:
            with Session(database_engine()) as db, db.begin():
                close_without_capture(db, order.id, abandon=how == "abandon")
        self.done[how] += 1

    def pick_up(self, index: int, action: str) -> None:
        order = self.order(index, "kept")
        if order is None or not order.snapshot["request"]["pickup_store_id"]:
            return
        with Session(database_engine()) as db:
            payment = db.get_one(Payment, order.id)
        path = str(order.id)
        due = order.total_minor
        if payment.state == "deposit_paid":
            due -= payment.expected_minor
        elif payment.state != "cash_due":
            if action == "collect":
                self.desk("collect", f"{path}/collect", trade_in_confirmed=True)
            elif order.snapshot["quote"]["trade_in_id"]:
                self.desk(
                    "old bike refused",
                    f"{path}/trade-in-refusal",
                    problem="does_not_match",
                    reason="Cracked",
                    customer_has_bike=index % 2 == 0,
                )
            return
        paid = {"amount_minor": due, "trade_in_confirmed": True}
        self.desk(
            f"cash pickup {action}",
            f"{path}/cash/pickup",
            action=action,
            **(paid if action == "collect" else {"reason": "Changed mind"}),
        )

    def move_between_stores(self, index: int, action: str) -> None:
        if not (moved := self.rows(Transfer)):
            return
        row = moved[index % len(moved)]
        order = self.order_by_id(row.order_id)
        if action != "book":
            self.desk(f"transfer {action}", f"{order.id}/transfers/{row.id}/{action}")
            return
        self.answered(
            "book pickup",
            self.buyer.post(
                f"/api/orders/{order.id}/appointments",
                headers=headers,
                json={
                    "slot_id": pickup_slot(row.destination_store_id),
                    "revision": order.revision,
                },
            ),
        )

    def order_by_id(self, order_id: UUID) -> Order:
        with Session(database_engine(), expire_on_commit=False) as db:
            return db.get_one(Order, order_id)

    def parcel(self, index: int, action: str, saleable: bool) -> None:
        if not (sent := self.rows(Shipment)):
            return
        row = sent[index % len(sent)]
        path = f"{row.order_id}/shipments/{row.id}"
        with Session(database_engine()) as db:
            payment = db.get_one(Payment, row.order_id)
        if action == "dispatch":
            self.desk("dispatch", f"{path}/dispatch", tracking="demo")
            return
        cash = payment.method == "cash_delivery"
        if action == "deliver" and not cash:
            self.desk("deliver", f"{path}/deliver")
            return
        data: dict[str, object] = {"action": action, "reason": "At the door"}
        if action == "deliver":
            data = {"action": "collect", "amount_minor": payment.expected_minor}
        elif action == "absent":
            data["failed_attempts"] = min(row.cash_delivery_attempts, 1)
        elif action == "return":
            data["condition"] = "saleable" if saleable else "quarantine"
        done = self.desk(
            f"parcel {'cash ' if cash else ''}{action}",
            f"{path}/{'cash' if cash else 'attempt'}",
            **data,
        )
        if done and action == "return" and not saleable:
            self.damaged |= {
                unit.id
                for unit in self.units(row.order_id)
                if unit.shipment_id == row.id
            }

    def cancel(self, index: int, one: bool) -> None:
        order = self.order(index, "kept", "closed")
        if order is None:
            return
        parcels = [
            str(row.id) for row in self.rows(Shipment) if row.order_id == order.id
        ]
        key = cash_headers(uuid4().hex)
        body = {
            "revision": order.revision,
            "shipment_ids": parcels[:1] if one else parcels,
        }
        path = f"/api/orders/{order.id}/cancel"
        first = self.buyer.post(path, headers=key, json=body)
        if self.answered("cancel", first):
            assert self.buyer.post(path, headers=key, json=body).json() == first.json()

    def ask_return(
        self, index: int, issue: str | None, exchange: bool, both: bool
    ) -> None:
        received = {
            row.order_id for row in self.rows(Appointment) if row.state == "collected"
        } | {row.id for row in self.rows(Shipment) if row.delivered_at}
        units = [
            (line.order_id, unit.id, line.sku)
            for line in self.rows(OrderLine)
            for unit in self.units(line.order_id)
            if unit.line_id == line.id
            and unit.disposition == "active"
            and (line.order_id in received or unit.shipment_id in received)
        ]
        if not units:
            return
        order_id, unit, sku = units[index % len(units)]
        ids = [str(unit)]
        if both:
            ids += [str(o) for i, o, _ in units if i == order_id and o != unit][:1]
        data: dict[str, object] = {"unit_ids": ids, "reason": "Back", "issue": issue}
        if exchange and issue == "change_of_mind" and len(ids) == 1:
            if sku not in self.skus[:2]:
                return
            data["exchange_sku"] = self.skus[1 - self.skus.index(sku)]
        self.answered(
            f"ask {'exchange' if 'exchange_sku' in data else 'return'}",
            self.buyer.post(
                f"/api/orders/{order_id}/returns",
                headers=cash_headers(uuid4().hex),
                json=data,
            ),
        )

    def go_on_with_return(
        self, index: int, other: str | None, damaged: bool, found: str
    ) -> None:
        if not (claims := self.open_claims()):
            return
        claim = claims[index % len(claims)]
        action = other or {
            "requested": "approve",
            "approved": "receive",
            "received": "exchange" if claim.exchange_lot else "settle",
        }.get(claim.status, "settle")
        if action == "withdraw":
            self.answered(
                "withdraw",
                self.buyer.post(
                    f"/api/orders/{claim.order_id}/returns/{claim.id}/withdraw",
                    headers=cash_headers(uuid4().hex),
                ),
            )
            return
        done = self.desk(
            f"return {action}",
            f"{claim.order_id}/returns/{claim.id}",
            action=action,
            reason="Looked at",
            condition="damaged" if damaged else "saleable",
            verified_issue=found,
        )
        if done and action == "receive" and damaged:
            self.damaged.add(claim.unit_id)

    def visit(self, index: int, action: str, by_shop: bool) -> None:
        if not (visits := self.rows(Booking)):
            return
        row = visits[index % len(visits)]
        if action == "no-show" and row.state == "booked":
            with Session(database_engine()) as db, db.begin():
                booking = db.get_one(Booking, row.id)
                length = booking.ends_at - booking.starts_at
                booking.starts_at = database_time(db) - timedelta(minutes=20)
                booking.ends_at = booking.starts_at + length
        staff = by_shop or action != "cancel"
        client = self.admin if staff else self.buyer
        self.answered(
            f"visit {action}",
            client.post(
                f"/api{'/admin' if staff else ''}/bookings/{row.id}/{action}",
                headers=headers,
                json={"revision": row.revision, "reason": "Said so"},
            ),
        )

    def send_refunds(self, answer: RefundStatus) -> None:
        """The payment worker sends what is due; cash is paid at the desk."""
        self.provider.answer = answer
        for refund in self.rows(Refund):
            if refund.status == "cash_due":
                self.desk(
                    "cash refund",
                    f"{refund.order_id}/cash/refunds/{refund.id}/pay",
                    amount_minor=refund.amount_minor,
                )
            else:
                submit_refund(database_engine(), self.provider, refund.id)

    def days_pass(self, days: int) -> None:
        """Move what already happened into the past: points ripen and run out."""
        back = timedelta(days=days)
        with Session(database_engine()) as db, db.begin(), rewriting(db):
            mine = select(Order.id).where(Order.principal == self.user)
            for entry in db.scalars(
                select(RewardEntry).where(
                    RewardEntry.user_id == self.user, RewardEntry.kind == "earn"
                )
            ):
                assert entry.usable_at and entry.expires_at
                entry.usable_at -= back
                entry.expires_at -= back
            for event in db.scalars(
                select(OrderHistory).where(OrderHistory.order_id.in_(mine))
            ):
                event.recorded_at -= back
            for parcel in db.scalars(
                select(Shipment).where(
                    Shipment.order_id.in_(mine), Shipment.delivered_at.is_not(None)
                )
            ):
                assert parcel.delivered_at is not None
                parcel.delivered_at -= back
            for claim in db.scalars(
                select(ReturnClaim).where(ReturnClaim.order_id.in_(mine))
            ):
                claim.requested_at -= back
                claim.cutoff_at -= back
                if claim.exchange_expires_at is not None:
                    claim.exchange_expires_at -= back
        expire_exchanges(database_engine())

    def shelf(self, store: int, delta: int, variant: int) -> None:
        if not delta:
            return
        variant %= 3
        with Session(database_engine()) as db:
            stock = db.scalars(
                select(Inventory).where(
                    Inventory.store_id == self.stores[store],
                    Inventory.variant_id == self.variants[variant],
                )
            ).one()
        self.answered(
            "shelf",
            self.admin.post(
                f"/api/admin/stock/{self.stores[store]}",
                headers=headers,
                json={
                    "sku": self.skus[variant],
                    "lot": stock.lot,
                    "action": "adjust",
                    "delta": delta,
                    "revision": stock.revision,
                    "reason": "Counted",
                },
            ),
        )

    def opening(self, deposit: bool) -> list[Callable[[], object]]:
        """A sale and a return that the shop has no reason to refuse.

        So no story passes only because the shop refused all of its random steps.
        """
        price = deposit_price if deposit else bike_price

        def buy() -> None:
            self.buy(
                bikes=2,
                parts=1,
                size=False,
                way="pickup",
                english=not deposit,
                cash=False,
                saving="codes",
                share=1,
                service=False,
                paid=True,
            )
            [deal] = self.deals.values()
            assert deal.saving and bool(deal.deposit) == deposit

        def go_on() -> None:
            self.go_on_with_return(0, None, False, "unused")

        return [
            lambda: self.new_terms(1_000, 100, 50, 3_000, price, bikes=True),
            buy,
            lambda: self.pick_up(0, "collect"),
            lambda: self.ask_return(0, "change_of_mind", exchange=False, both=False),
            go_on,
            go_on,
            go_on,
            lambda: self.send_refunds("succeeded"),
        ]

    def step(self, random: Random) -> None:
        kind = random.choices(list(weights), list(weights.values()))[0]
        index, yes = random.randrange(8), random.random() < 0.5
        some, choice = random.random(), random.choice
        print(f"{kind} {index} {yes} {some:.2f}")
        if kind == "buy":
            saving = choice(
                ["", "points", "points", "code", "codes", "all", "trade-in"]
            )
            self.buy(
                bikes=choice([0, 1, 1, 2]),
                parts=choice([0, 1, 2, 3]),
                size=yes,
                way=choice(["pickup", "pickup", "far", "delivery", "delivery"]),
                english=some < 0.3,
                cash=index < 3,
                saving=saving,
                share=choice([1, 37, 100]),
                service=index % 4 == 1,
                paid=index != 7,
            )
        elif kind == "go on":
            self.go_on(index, yes)
        elif kind == "terms":
            self.new_terms(
                earn=choice([1_000, 7_777, 100_000]),
                redeem=choice([1, 10, 100]),
                percent=choice([1, 10, 50]),
                cap=choice([3_000, 9_999, 10_000]),
                price=choice([1, 999, bike_price, bike_price, deposit_price]),
                bikes=yes,
            )
        elif kind == "pay":
            self.pay(index, choice(["first", "second"]))
        elif kind == "give up":
            self.give_up(index, choice(["overdue", "nothing paid", "abandon"]))
        elif kind == "pick up":
            self.pick_up(index, choice(["collect", "refuse"]))
        elif kind == "move":
            self.move_between_stores(index, choice(["dispatch", "receive", "book"]))
        elif kind == "parcel":
            self.parcel(
                index,
                choice(["dispatch", "deliver", "absent", "refuse", "return"]),
                saleable=yes,
            )
        elif kind == "cancel":
            self.cancel(index, one=yes)
        elif kind == "ask return":
            self.ask_return(
                index,
                choice(["change_of_mind", "change_of_mind", "faulty", None]),
                exchange=yes,
                both=some < 0.3,
            )
        elif kind == "return":
            self.go_on_with_return(
                index,
                "settle" if some > 0.9 else None if some > 0.2 else choice(ends),
                damaged=index == 0,
                found=choice(["unused", "unused", "unused", "faulty", "ineligible"]),
            )
        elif kind == "visit":
            self.visit(
                index,
                choice(["cancel", "check-in", "complete", "no-show", "correct"]),
                by_shop=yes,
            )
        elif kind == "send refunds":
            self.send_refunds(choice(["succeeded", "pending", "failed"]))
        elif kind == "days pass":
            self.days_pass(choice([3, 9, 9, 45]))
        else:
            self.shelf(int(yes), random.randint(-5, 5), index)

    # What must be true after every step.

    def units(self, order_id: UUID) -> list[OrderUnit]:
        with Session(database_engine(), expire_on_commit=False) as db:
            return list(
                db.scalars(
                    select(OrderUnit)
                    .join(OrderLine)
                    .where(OrderLine.order_id == order_id)
                    .order_by(OrderLine.sku, OrderUnit.ordinal)
                )
            )

    def money_adds_up(self) -> None:
        claims: dict[UUID, set[str]] = {}
        for claim in self.rows(ReturnClaim):
            claims.setdefault(claim.unit_id, set()).add(claim.status)
        bookings, refunds = self.rows(Booking), self.rows(Refund)
        captures = self.rows(CaptureDecision)
        for capture in captures:
            back = sum(
                row.amount_minor
                for row in refunds
                if row.settlement_key == capture.settlement_key
            )
            assert back <= capture.amount_minor, "more goes back than was paid"
            if capture.outcome == "reversal":
                assert back == capture.amount_minor
        for key, sent in Counter(
            {
                key: sum(
                    row.amount_minor
                    for made, row in self.provider.refunds.items()
                    if self.provider.intents[made] == key and row.status != "failed"
                )
                for key in self.provider.intents.values()
            }
        ).items():
            [paid] = [c.amount_minor for c in captures if c.settlement_key == key]
            assert sent <= paid, "the card company was asked for more than was paid"
        collected = {
            row.order_id for row in self.rows(Appointment) if row.state == "collected"
        }
        bike_lines = {
            row.id for row in self.rows(OrderLine) if row.sku in self.skus[:2]
        }
        methods = {row.order_id: row.method for row in self.rows(Payment)}
        with Session(database_engine(), expire_on_commit=False) as db:
            orders = db.scalars(select(Order).where(Order.id.in_(self.orders))).all()
            parts = {
                (row.unit_id, row.refund_id): row.amount_minor
                for row in db.scalars(
                    select(RefundUnit).where(
                        RefundUnit.refund_id.in_([row.id for row in refunds])
                    )
                )
            }
        for order in orders:
            quote = order.snapshot["quote"]
            units = self.units(order.id)
            # The item given in exchange carries the price from there on.
            bought = [u for u in units if "exchanged" not in claims.get(u.id, set())]
            visits = [row for row in bookings if row.order_id == order.id]
            saving = (
                quote["discount_minor"]
                + quote["reward_minor"]
                + quote["trade_in_minor"]
            )
            assert all(
                0 <= unit.net_minor == unit.gross_minor - unit.discount_minor
                for unit in units
            )
            assert sum(unit.discount_minor for unit in bought) == saving
            deal = self.deals[order.id]
            assert sum(unit.gross_minor for unit in bought) == deal.goods
            assert saving == deal.saving
            # Every item carries its part of the saving, to one dong or cent.
            shared = [u for u in bought if not deal.on_bikes or u.line_id in bike_lines]
            whole = sum(unit.gross_minor for unit in shared)
            for unit in bought:
                part = saving * unit.gross_minor if unit in shared else 0
                assert abs(unit.discount_minor - Fraction(part, whole or 1)) <= 1
            services = sum(row.net_minor for row in visits)
            assert services == deal.services and quote["fee_minor"] == deal.fee
            assert quote["deposit_minor"] == deal.deposit
            total = sum(unit.net_minor for unit in bought) + services
            assert (
                total + quote["fee_minor"] == order.total_minor == quote["total_minor"]
            )

            sales = {
                row.settlement_key: row.amount_minor
                for row in captures
                if row.order_id == order.id and row.outcome == "sale"
            }
            parcels = [r for r in self.rows(Shipment) if r.order_id == order.id]
            if order.state == "kept":
                taken = sum(sales.values())
                if order.id in collected or any(row.delivered_at for row in parcels):
                    assert taken == deal.total, "handed over for another price"
                elif methods[order.id] == "card":
                    assert taken == (deal.deposit or deal.total)
                else:
                    assert not taken
            mine = [row for row in refunds if row.settlement_key in sales]
            if order.state == "pending" or not sales:
                assert not mine
                continue
            back = sum(row.amount_minor for row in mine)
            if order.state == "closed":
                assert back == sum(sales.values()), "a closed order keeps money"
                continue
            given_back = [
                unit
                for unit in bought
                if "completed" in claims.get(unit.id, set())
                or unit.disposition not in ("active", "quarantined")
                or (
                    unit.disposition == "quarantined"
                    and "rejected" not in claims.get(unit.id, set())
                )
            ]
            coming = {row.id for row in parcels if row.status == "returning"}
            due = sum(u.net_minor for u in given_back if u.shipment_id not in coming)
            if parcels and all(row.status == "cancelled" for row in parcels):
                due += quote["fee_minor"]
            for row in visits:
                if row.state in (
                    "cancelled_by_shop",
                    "cancelled_by_customer",
                    "corrected",
                ):
                    due += row.net_minor
                elif row.state == "no_show":
                    # The shop keeps 30 percent of a visit that nobody came to.
                    due += row.net_minor - rounded(Fraction(row.net_minor * 30, 100))
            assert back == due, "refunds are not the price of what came back"
            for unit in units:
                shares = [
                    unit.net_minor if amount is None else amount
                    for (unit_id, _), amount in parts.items()
                    if unit_id == unit.id
                ]
                assert sum(shares) <= unit.net_minor, "one item was refunded twice"

    def points_add_up(self) -> None:
        mine = select(RewardEntry).where(RewardEntry.user_id == self.user)
        with Session(database_engine(), expire_on_commit=False) as db:
            entries = db.scalars(mine).all()
            now = database_time(db)
            left = balance(db, self.user, now)
            owned = lots(db, self.user)
        # Settling an order again without a new event changes nothing.
        with Session(database_engine()) as db:
            for order_id in sorted({row.order_id for row in entries if row.order_id}):
                order = locked_order(db, order_id)
                assert order is not None
                sync_rewards(db, order)
            db.flush()
            settled = db.scalars(mine.where(RewardEntry.kind != "expire")).all()
            assert len(settled) == sum(row.kind != "expire" for row in entries)
            db.rollback()
        # Points taken back after they were spent are a debt: the one way below zero.
        reversed_lots = {row.source for row in entries if row.kind == "reverse"}
        for lot in owned:
            assert lot.points <= lot.earn.points
            assert lot.points >= 0 or lot.earn.key in reversed_lots
        assert left >= 0 or reversed_lots
        by_order: dict[tuple[UUID | None, str], int] = {}
        for row in entries:
            key = (row.order_id, row.kind)
            by_order[key] = by_order.get(key, 0) + row.points
        closed: dict[UUID, set[str]] = {}
        for claim in self.rows(ReturnClaim):
            closed.setdefault(claim.unit_id, set()).add(claim.status)
        expired = {row.source for row in entries if row.kind == "expire"}
        for paid in self.orders:
            order = self.order_by_id(paid)
            if order.snapshot["quote"]["reward_rule_version"] is None:
                continue
            spent = -by_order.get((paid, "redeem"), 0)
            restored = by_order.get((paid, "restore"), 0)
            taken = -by_order.get((paid, "reverse"), 0)
            earned = by_order.get((paid, "earn"), 0)
            if order.state not in ("kept", "closed"):
                assert restored == taken == earned == 0
                continue
            units = [
                unit
                for unit in self.units(paid)
                if "exchanged" not in closed.get(unit.id, set())
            ]
            kept = [
                unit
                for unit in units
                if order.state == "kept"
                and "completed" not in closed.get(unit.id, set())
                and (
                    "rejected" in closed.get(unit.id, set())
                    or unit.disposition == "active"
                )
            ]
            saved = sum(unit.discount_minor for unit in units)
            still_saved = sum(unit.discount_minor for unit in kept)
            share = spent * (saved - still_saved) // max(saved, 1) if kept else spent
            assert restored == share, "not the points that paid for what came back"
            deal = self.deals[paid]
            assert spent == deal.points, "not the points the customer chose"
            kept_vnd = sum(unit.net_minor for unit in kept)
            if deal.english:
                kept_vnd = int(kept_vnd * vnd_per_usd / 100)
            due = kept_vnd // deal.earn_vnd
            assert 0 <= taken <= earned
            # Points that ran out are not taken a second time.
            if earned and f"earn:{paid}" not in expired:
                assert earned - taken == due, "not the points of what was kept"

    def stock_adds_up(self) -> None:
        moved: Counter[tuple[int, int]] = Counter()
        held: Counter[tuple[int, int]] = Counter()
        out: Counter[UUID] = Counter()
        for row in self.rows(StockMovement):
            moved[row.store_id, row.variant_id] += row.physical_delta
            held[row.store_id, row.variant_id] += row.held_delta
            out[row.order_id] -= row.physical_delta
        with Session(database_engine(), expire_on_commit=False) as db:
            for desk in db.scalars(
                select(DeskStockMovement).where(
                    DeskStockMovement.variant_id.in_(self.variants)
                )
            ):
                moved[desk.store_id, desk.variant_id] += desk.delta
            stocks = db.scalars(
                select(Inventory).where(Inventory.variant_id.in_(self.variants))
            ).all()
            waiting = db.execute(
                select(HoldLine.store_id, HoldLine.variant_id, HoldLine.quantity)
                .join(Hold)
                .where(HoldLine.variant_id.in_(self.variants), Hold.state == "active")
            ).all()
        for stock in stocks:
            key = (stock.store_id, stock.variant_id)
            assert 0 <= stock.held <= stock.on_hand
            assert stock.on_hand == start_stock + moved[key]
            assert stock.held == held[key]
        exchanges = sum(row.exchange_lot is not None for row in self.rows(ReturnClaim))
        assert sum(s.held for s in stocks) == exchanges + sum(q for *_, q in waiting)
        ended = {
            row.unit_id
            for row in self.rows(ReturnClaim)
            if row.status in ("completed", "exchanged")
        }
        returned = {row.id for row in self.rows(Shipment) if row.status == "returned"}
        for line in {row.order_id for row in self.rows(OrderLine)}:
            units = self.units(line)
            for unit in units:
                if unit.id in ended or unit.shipment_id in returned:
                    place = "quarantined" if unit.id in self.damaged else "restored"
                    assert unit.disposition == place, "a returned item is not in stock"
            gone = [u for u in units if u.disposition != "restored"]
            order = self.order_by_id(line)
            never_sold = order.state in ("pending", "checking") or not out[line]
            assert out[line] == (0 if never_sold else len(gone))
            if order.state == "kept" and never_sold:
                assert not gone, "a sold item never left the stock"


@pytest.fixture
def money_shop(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    monkeypatch.setenv("DATABASE_URL", os.environ["TORI_TEST_DATABASE_URL"])
    monkeypatch.setenv("APP_ORIGIN", origin)
    monkeypatch.setenv("STRIPE_SECRET_KEY", "sk_test_fixture")
    monkeypatch.setenv("TORI_CASH_ENABLED", "1")
    monkeypatch.delenv("STRIPE_LOG", raising=False)

    def no_network(*_: object) -> None:
        raise AssertionError("a story wants to reach the network")

    # The database driver has its own sockets; everything else goes through here.
    monkeypatch.setattr(socket.socket, "connect", no_network)
    with Session(database_engine()) as db:
        cap = db.scalars(select(DiscountPolicy.cap_bps)).one()
        rate = ExchangeRate(
            source=uuid4().hex,
            vnd_per_usd=Decimal(str(float(vnd_per_usd))),
            effective_on=database_time(db).astimezone(local_time).date(),
        )
        db.add(rate)
        db.flush()
        rate_id = rate.id
        db.commit()
    yield
    # Shop-wide rules: leave them as the other tests expect them.
    with Session(database_engine()) as db, db.begin():
        db.execute(update(DiscountPolicy).values(cap_bps=cap))
        # Quotes keep it, so it cannot go; a rate of a day to come counts for nobody.
        db.execute(
            update(ExchangeRate)
            .where(ExchangeRate.id == rate_id)
            .values(effective_on=date(2999, 1, 1))
        )
    with TestClient(app, base_url=origin, client=(uuid4().hex, 5000)) as admin:
        staff_login(admin, None)
        publish(admin, {})


@pytest.mark.parametrize("seed", range(int(first), int(last) + 1))
def test_money_points_and_stock_add_up_after_any_steps(
    money_shop: None, seed: int
) -> None:
    random = Random(seed)
    print(f"TORI_MONEY_SEEDS={seed}-{seed}")
    shop = Shop()
    try:
        opening = shop.opening(deposit=seed % 2 == 0)
        for number in range(40):
            shop.may_refuse = number >= len(opening)
            if shop.may_refuse:
                shop.step(random)
            else:
                opening[number]()
            if number == len(opening) - 1:
                assert shop.done["return settle: ok"] == 1
                # After a deposit both the card and the cash give some back.
                assert {row.status for row in shop.rows(Refund)} == {"succeeded"}
            shop.money_adds_up()
            shop.points_add_up()
            shop.stock_adds_up()
    finally:
        for step, times in sorted(shop.done.items()):
            print(f"{times:6} {step}")
        shop.close()
