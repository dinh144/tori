"""Demo activity: cash orders, free workshop assessments and stock receipts.

Everything goes through the shop's own API in this process, so stock, payments,
history and audit rows follow the same rules as real use. Demo customers live at
`demo_activity_domain`, whose mail the mail worker closes unsent. Each item has a
fixed key, so a second run adds nothing; an order a crashed run left half done is
taken on to its planned outcome, each step replayed under its key. Finished orders and
stock receipts are then given the times of the plan (`demo_history`), over the 26 weeks
before the end day; open orders are put one to four days back, with their deadline and
pickup time still ahead. The append-only ledgers (audit, handover, frame numbers,
rewards) refuse any change, so they keep the time of the seed run.
"""

import os
import re
import secrets
from collections import Counter
from datetime import date, datetime, time, timedelta
from random import Random
from typing import Any, NamedTuple
from uuid import UUID

from fastapi.testclient import TestClient
from sqlalchemy import ColumnElement, Select, func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Mapped, Session

from tori.account_mail import demo_activity_domain
from tori.auth import passwords
from tori.demo import pickup_capacity
from tori.demo_history import (
    History,
    Plan,
    Receipt,
    customer_count,
    default_orders,
    default_seed,
    moment,
    plan_history,
    planned,
    staff_before,
    store_codes,
    weeks,
)
from tori.models import (
    Appointment,
    Assessment,
    DeskStockMovement,
    Inventory,
    Order,
    OrderAction,
    OrderClaim,
    OrderHistory,
    OutboxJob,
    Payment,
    PickupSlot,
    Product,
    ProductView,
    Quote,
    Refund,
    RefundAttempt,
    ReturnClaim,
    Service,
    Shipment,
    Store,
    SupportThread,
    TradeIn,
    User,
    Variant,
)
from tori.popularity import recent_days
from tori.rates import database_time, local_time
from tori.refunds import ChargeSnapshot, ProviderRefund, submit_refund

provinces = {"hcmc": "ho-chi-minh", "hanoi": "ha-noi"}
booking_count = 30
# Written in the backdating transaction, so a rerun knows not to move it twice.
backdated = "demo-activity:backdated"
iso_time = re.compile(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}\S*")
iso_day = re.compile(r"\d{4}-\d{2}-\d{2}")


def back(value: Any, delta: timedelta, days: int, until: datetime | None = None) -> Any:
    """The value moved back by delta, a plain date by days, ISO strings in JSON too.

    What lies after `until` stays.
    """
    if isinstance(value, datetime):
        return value if until and value > until else value - delta
    if isinstance(value, date):
        if until and value > until.astimezone(local_time).date():
            return value
        return value - timedelta(days=days)
    if isinstance(value, dict):
        return {key: back(item, delta, days, until) for key, item in value.items()}
    if isinstance(value, list):
        return [back(item, delta, days, until) for item in value]
    if isinstance(value, str) and iso_time.fullmatch(value):
        moved = back(datetime.fromisoformat(value), delta, days, until).isoformat()
        return moved.replace("+00:00", "Z") if value.endswith("Z") else moved
    if isinstance(value, str) and iso_day.fullmatch(value):
        return back(date.fromisoformat(value), delta, days, until).isoformat()
    return value


def move_back(
    rows: Any,
    delta: timedelta,
    days: int,
    *names: str,
    until: datetime | None = None,
) -> None:
    for row in rows:
        for name in names:
            setattr(row, name, back(getattr(row, name), delta, days, until))


def reached(db: Session, order_id: UUID) -> str | None:
    return (
        db.scalar(select(Refund.status).where(Refund.order_id == order_id))
        or db.scalar(select(Shipment.status).where(Shipment.order_id == order_id))
        or db.scalar(select(Payment.state).where(Payment.order_id == order_id))
    )


# A return follows the hand-over by a day, its refund by four.
asked_after = timedelta(days=1)
settled_after = timedelta(days=4)


class Stages(NamedTuple):
    placed: datetime
    shipped: datetime
    missed: datetime
    done: datetime

    def of(self, operation: str) -> datetime:
        """The time of one line of the order's history."""
        for start, at in (
            ("dispatch:", self.shipped),
            ("cash:absent:", self.missed),
            ("cash:return:", self.done + timedelta(days=2)),
            ("returns:", self.done + asked_after),
            ("return:approve:", self.done + asked_after),
            ("return:receive:", self.done + settled_after),
            ("return:settle:", self.done + settled_after),
            ("cash:refund:", self.done + settled_after),
        ):
            if operation.startswith(start):
                return at
        return self.done


class NoProviderCalls:
    """Cash refunds never reach Stripe; fail loudly if one tries."""

    def check_charge(self, intent_id: str) -> ChargeSnapshot:
        raise AssertionError("demo activity must not check a Stripe charge")

    def submit(self, intent_id: str, amount_minor: int, key: str) -> ProviderRefund:
        raise AssertionError("demo activity must not submit a Stripe refund")


def customer_email(number: int) -> str:
    return f"khach-demo-{number:02}@{demo_activity_domain}"


def by(principal: Mapped[UUID], email: str) -> ColumnElement[bool]:
    """The row's principal is the demo person with this address."""
    return principal.in_(select(User.id).where(func.lower(User.email) == email))


def demo_order(key: str, email: str) -> Select[Order]:
    """The order under this key only if the seed's demo customer placed it."""
    return select(Order).where(
        Order.request_key == key,
        by(Order.principal, email),
        Order.snapshot["contact"]["email"].astext == email,
    )


staff_emails = {
    "admin": f"quan-tri-demo@{demo_activity_domain}",
    "hcmc": f"nhan-vien-demo-hcmc@{demo_activity_domain}",
    "hanoi": f"nhan-vien-demo-hanoi@{demo_activity_domain}",
}


receipt_prefix = "Dữ liệu demo: nhập hàng mẫu (demo-activity-"


def receipt_reason(receipt: Receipt) -> str:
    return f"{receipt_prefix}{receipt.store}-{receipt.sku}-{receipt.batch + 1})"


class Activity:
    def __init__(self, engine: Engine, app: Any, history: History) -> None:
        self.engine = engine
        self.app = app
        self.joined = {
            customer_email(number): at for number, at in history.joined.items()
        }
        self.opened = history.opened
        self.origin = os.environ.get("APP_ORIGIN", "http://localhost:5173")
        self.headers = {"Origin": self.origin}
        self.clients: dict[str, TestClient] = {}
        with Session(engine) as db:
            self.stores = {
                store.code: store.id
                for store in db.scalars(
                    select(Store).where(Store.code.in_(store_codes))
                )
            }

    def client(self, email: str, role: str, store: str | None) -> TestClient:
        """A signed-in client; the password is new each run and never shown."""
        if email in self.clients:
            return self.clients[email]
        password = secrets.token_urlsafe(24)
        password_hash = passwords.hash(password)
        with Session(self.engine) as db, db.begin():
            db.execute(
                insert(User)
                .values(
                    email=email,
                    password_hash=password_hash,
                    created_at=self.joined.get(email, self.opened),
                    email_verified_at=self.joined.get(email, self.opened),
                    role=role,
                    store_id=self.stores[store] if store else None,
                )
                .on_conflict_do_update(
                    index_elements=[func.lower(User.email)],
                    set_={"password_hash": password_hash},
                )
            )
        # Its own address, so the order and login limits count each demo person apart.
        # In-process https, so the browser-only Secure session cookie is kept.
        base = "https://" + self.origin.split("://", 1)[-1]
        client = TestClient(self.app, base_url=base, client=(email, 50000))
        login = client.post(
            "/api/auth/login",
            headers=self.headers,
            json={"email": email, "password": password},
        )
        if login.status_code != 200:
            raise SystemExit(
                f"Could not sign in as {email} (HTTP {login.status_code}). "
                "If the demo accounts were locked, unlock them, rerun, then lock them again."
            )
        self.clients[email] = client
        return client

    def customer(self, number: int) -> TestClient:
        return self.client(customer_email(number), "customer", None)

    def staff(self, store: str | None) -> TestClient:
        return self.client(
            staff_emails[store or "admin"], "staff" if store else "admin", store
        )

    def post(self, client: TestClient, path: str, key: str, body: Any) -> Any:
        done = client.post(
            path, headers={**self.headers, "Idempotency-Key": key}, json=body
        )
        assert done.status_code in (200, 201), (path, done.text)
        return done.json()

    # Stock receipts -------------------------------------------------------

    def receive(self, receipt: Receipt) -> bool:
        """Whether a receipt was added; one a crash left at its real time is moved."""
        store, sku = receipt.store, receipt.sku
        reason = receipt_reason(receipt)
        mine = (
            select(DeskStockMovement)
            .join(Variant, Variant.id == DeskStockMovement.variant_id)
            .where(
                DeskStockMovement.store_id == self.stores[store],
                Variant.sku == sku,
                DeskStockMovement.action == "receive",
                DeskStockMovement.reason == reason,
                by(DeskStockMovement.actor_id, staff_emails[store]),
            )
        )
        with Session(self.engine) as db:
            found = db.scalar(mine.limit(1)) is not None
        if not found:
            self.add_receipt(store, sku, receipt.units, reason)
        with Session(self.engine) as db, db.begin():
            for row in db.scalars(mine.with_for_update(of=DeskStockMovement)):
                # Planned times are whole seconds, the clock's are not.
                if row.recorded_at.microsecond:
                    row.recorded_at = receipt.at
        return not found

    def add_receipt(self, store: str, sku: str, units: int, reason: str) -> None:
        store_id = self.stores[store]
        with Session(self.engine) as db:
            row = db.scalar(
                select(Inventory)
                .join(Variant, Variant.id == Inventory.variant_id)
                .where(Inventory.store_id == store_id, Variant.sku == sku)
                .order_by(Inventory.lot)
            )
            assert row is not None, (store, sku)
            lot, revision = row.lot, row.revision
        staff = self.staff(store)
        done = staff.post(
            f"/api/admin/stock/{store_id}",
            headers=self.headers,
            json={
                "sku": sku,
                "lot": lot,
                "action": "receive",
                "delta": units,
                "revision": revision,
                "reason": reason,
            },
        )
        assert done.status_code == 200, done.text

    # Orders ---------------------------------------------------------------

    def slot(self, store: str, index: int) -> int:
        """A pickup time two or more days ahead: a bike needs a day of preparation."""
        with Session(self.engine) as db:
            soon = database_time(db) + timedelta(days=2)
            slots = list(
                db.scalars(
                    select(PickupSlot.id)
                    .where(
                        PickupSlot.store_id == self.stores[store],
                        PickupSlot.starts_at >= soon,
                    )
                    .order_by(PickupSlot.starts_at, PickupSlot.id)
                )
            )
        assert slots, f"no pickup times at {store}: run python -m tori.demo first"
        return slots[index % len(slots)]

    def place(self, plan: Plan, index: int) -> tuple[TestClient, UUID, int]:
        buyer = self.customer(plan.customer)
        cart = buyer.get("/api/cart").json()
        # A refused or cancelled order gives its goods back to the cart.
        for line in cart["lines"]:
            cart = buyer.delete(
                f"/api/cart/lines/{line['sku']}",
                headers=self.headers,
                params={
                    "checkout_id": cart["checkout_id"],
                    "revision": cart["revision"],
                },
            ).json()
        for sku, quantity in plan.basket.items():
            cart = buyer.put(
                f"/api/cart/lines/{sku}",
                headers=self.headers,
                json={
                    "checkout_id": cart["checkout_id"],
                    "revision": cart["revision"],
                    "quantity": quantity,
                },
            ).json()
        destination: dict[str, Any] = (
            {
                "pickup_store_id": self.stores[plan.store],
                "pickup_slot_id": self.slot(plan.store, index),
            }
            if plan.method == "cash_pickup"
            else {
                "delivery_locality": provinces[plan.store],
                "delivery_address": f"Địa chỉ demo số {plan.customer}, không có thật",
            }
        )
        quote = self.post(
            buyer,
            "/api/quotes",
            plan.key,
            {
                "checkout_id": cart["checkout_id"],
                "revision": cart["revision"],
                "locale": "vi",
                "payment_method": plan.method,
                **destination,
            },
        )
        placed = self.post(
            buyer,
            "/api/orders",
            plan.key,
            {
                "checkout_id": cart["checkout_id"],
                "revision": cart["revision"],
                "quote_id": quote["quote_id"],
                "payment_method": plan.method,
                "email": customer_email(plan.customer),
                "name": f"Khách demo {plan.customer:02}",
                # Numbers kept for fiction, so they can't reach a real person.
                "phone": f"+120255501{plan.customer:02}",
            },
        )
        return buyer, UUID(placed["order_id"]), placed["cash"]["amount_minor"]

    def run_order(self, plan: Plan, index: int) -> str | None:
        """What this run did to the order: added, resumed, expired, stuck, taken or
        nothing."""
        email = customer_email(plan.customer)
        expired = False
        with Session(self.engine) as db:
            order = db.scalar(demo_order(plan.key, email))
            if order is None and db.scalar(
                select(Order.id).where(Order.request_key == plan.key).limit(1)
            ):
                return "taken"
            if order is not None:
                order_id = order.id
                payment = db.get(Payment, order_id)
                # A crash left it half done and the server then voided it at its
                # deadline, stock given back: it ends there, whatever was planned.
                # A waiting pickup is never half done, so its voiding is no news.
                expired = (
                    plan.outcome != "wait"
                    and db.scalar(
                        select(OrderHistory.order_id).where(
                            OrderHistory.order_id == order_id,
                            OrderHistory.operation == "cash:expired",
                        )
                    )
                    is not None
                )
                # A waiting pickup is done once placed, also after the server voided it.
                done = (
                    expired
                    or plan.outcome == "wait"
                    or reached(db, order_id) == planned[plan.outcome]
                )
                dated = db.get(OrderAction, (order_id, backdated)) is not None
        result: str | None = None
        if order is None:
            buyer, order_id, amount = self.place(plan, index)
            self.act(plan, buyer, order_id, amount)
            result, dated = "added", False
        elif not done:
            # Taken steps replay under their keys; a dispatch is skipped once made.
            try:
                assert payment is not None
                buyer = self.customer(plan.customer)
                self.act(plan, buyer, order_id, payment.expected_minor)
                with Session(self.engine) as db:
                    assert reached(db, order_id) == planned[plan.outcome]
            except AssertionError:
                return "stuck"
            result = "resumed"
        # A voided order is finished, also when its plan would have left it open.
        if not dated:
            if not self.backdate(order_id, plan):
                return "taken"
            result = result or ("expired" if expired else "resumed")
        return result

    def act(self, plan: Plan, buyer: TestClient, order_id: UUID, amount: int) -> None:
        desk = f"/api/admin/orders/{order_id}"
        staff = self.staff(plan.store)
        key = plan.key
        if plan.method == "cash_pickup":
            if plan.outcome in ("collect", "refund"):
                self.post(
                    staff,
                    f"{desk}/cash/pickup",
                    key,
                    {"action": "collect", "amount_minor": amount},
                )
            elif plan.outcome == "refuse":
                self.post(
                    staff,
                    f"{desk}/cash/pickup",
                    key,
                    {
                        "action": "refuse",
                        "reason": "Dữ liệu demo: khách không đến nhận",
                    },
                )
            if plan.outcome == "refund":
                self.refund(buyer, order_id, key)
            return
        detail = buyer.get(f"/api/orders/{order_id}").json()
        shipment = detail["shipments"][0]["id"]
        path = f"{desk}/shipments/{shipment}"
        preparing = detail["shipments"][0]["status"] == "preparing"
        if plan.outcome == "cancel":
            self.post(
                buyer,
                f"/api/orders/{order_id}/shipments/{shipment}/cancel",
                key,
                {"revision": detail["revision"]},
            )
            return
        if preparing:
            # Not a number: nobody carries it, and no simulated ride is started.
            self.post(staff, f"{path}/dispatch", key, {"tracking": "Dữ liệu demo"})
        if plan.outcome == "missed":
            self.post(
                staff,
                f"{path}/cash",
                f"{key}-absent",
                {
                    "action": "absent",
                    "failed_attempts": 0,
                    "reason": "Dữ liệu demo: khách vắng nhà",
                },
            )
        if plan.outcome in ("deliver", "missed"):
            self.post(
                staff,
                f"{path}/cash",
                key,
                {"action": "collect", "amount_minor": amount},
            )
        elif plan.outcome == "returned":
            self.post(
                staff,
                f"{path}/cash",
                key,
                {"action": "refuse", "reason": "Dữ liệu demo: khách từ chối nhận"},
            )
            self.post(
                staff,
                f"{path}/cash",
                f"{key}-return",
                {
                    "action": "return",
                    "condition": "saleable",
                    "reason": "Dữ liệu demo: hàng về kho",
                },
            )

    def times(self, plan: Plan, placed: datetime, promised: date | None) -> Stages:
        """When each step of a finished order happened, as the plan has it."""
        day = placed.date()
        if plan.method == "cash_pickup":
            opens = (9, 13, 15)[plan.early_hours % 3]
            done = moment(day + timedelta(days=1 + plan.early_hours % 3), opens, 20)
            return Stages(placed, done, done, done)
        assert promised is not None
        shipped = moment(day + timedelta(days=1), 9, 10 * plan.early_hours)
        if plan.outcome == "cancel":
            done = placed + timedelta(minutes=30 * plan.early_hours)
            return Stages(placed, done, done, done)
        arrival = (
            promised + timedelta(days=plan.late_days)
            if plan.late_days
            else max(shipped.date(), promised - timedelta(days=plan.early_hours % 2))
        )
        done = moment(arrival, 11 + plan.early_hours, 15)
        # A missed first visit comes a few hours before the second.
        return Stages(placed, shipped, done - timedelta(hours=3), done)

    def backdate(self, order_id: UUID, plan: Plan) -> bool:
        """Every timestamp of one finished demo order, put at its planned time.

        False, with nothing changed, if the seed's demo customer did not place it.
        """
        mine: dict[Any, tuple[str, ...]] = {
            OrderClaim: ("claimed_at",),
            OutboxJob: ("next_run_at", "lease_until"),
            Payment: ("first_sent_at", "last_checked_at", "refund_lease_until"),
            Shipment: ("promised_on",),
        }
        with Session(self.engine) as db, db.begin():
            order = db.scalar(
                demo_order(plan.key, customer_email(plan.customer))
                .where(Order.id == order_id)
                .with_for_update()
            )
            if order is None:
                return False
            marker = OrderAction(
                order_id=order_id, key=backdated, digest="", response={}
            )
            db.add(marker)
            real = datetime.fromisoformat(order.snapshot["reserved_at"])
            if plan.placed is None:
                self.backdate_open(db, order, plan, real)
                return True
            delta = real - plan.placed
            days = (real.astimezone(local_time).date() - plan.placed.date()).days
            move_back([order], delta, days, "deadline", "snapshot")
            quote = db.get(Quote, order.quote_id)
            move_back([quote], delta, days, "expires_at", "snapshot")
            for model, names in mine.items():
                rows = db.scalars(select(model).where(model.order_id == order_id))
                move_back(rows, delta, days, *names)
            shipment = db.scalar(select(Shipment).where(Shipment.order_id == order_id))
            at = self.times(
                plan, plan.placed, shipment.promised_on if shipment else None
            )
            if shipment is not None:
                shipment.shipped_at = shipment.shipped_at and at.shipped
                shipment.delivered_at = shipment.delivered_at and at.done
            steps = db.scalars(
                select(OrderHistory)
                .where(OrderHistory.order_id == order_id)
                .order_by(OrderHistory.recorded_at)
            )
            for second, step in enumerate(steps):
                step.details = back(step.details, delta, days)
                step.recorded_at = at.of(step.operation) + timedelta(seconds=second)
            if plan.method == "cash_pickup":
                self.past_slot(db, order_id, at.done)
            for claim in db.scalars(
                select(ReturnClaim).where(ReturnClaim.order_id == order_id)
            ):
                # The cutoff runs from the hand-over, as the shop counted it.
                claim.cutoff_at += at.done - real
                claim.requested_at = at.done + asked_after
            for refund in db.scalars(select(Refund).where(Refund.order_id == order_id)):
                refund.created_at = at.done + asked_after
                refund.next_attempt_at = at.done + settled_after
                for attempt in db.scalars(
                    select(RefundAttempt).where(RefundAttempt.refund_id == refund.id)
                ):
                    attempt.first_sent_at = at.done + settled_after
                    if attempt.succeeded_at is not None:
                        attempt.succeeded_at = attempt.first_sent_at
        return True

    def backdate_open(
        self, db: Session, order: Order, plan: Plan, real: datetime
    ) -> None:
        """An open order was placed one to four days ago; what is still ahead stays."""
        number = int(plan.key[-3:])
        sent = plan.outcome == "shipped"
        day = real.astimezone(local_time).date() - timedelta(days=1 + number % 3 + sent)
        placed = moment(day, 9 + number % 10, number * 7 % 60)
        delta = real - placed
        days = (real.astimezone(local_time).date() - day).days
        # The offer of a quote ends ten minutes after it was made.
        until = real + timedelta(minutes=10)
        quote = db.get(Quote, order.quote_id)
        move_back([order], delta, days, "snapshot", until=until)
        move_back([quote], delta, days, "expires_at", "snapshot", until=until)
        shipped = moment(day + timedelta(days=1), 9, number % 60)
        for shipment in db.scalars(
            select(Shipment).where(Shipment.order_id == order.id)
        ):
            shipment.shipped_at = shipment.shipped_at and shipped
        for claim in db.scalars(
            select(OrderClaim).where(OrderClaim.order_id == order.id)
        ):
            claim.claimed_at -= delta
        for step in db.scalars(
            select(OrderHistory).where(OrderHistory.order_id == order.id)
        ):
            step.details = back(step.details, delta, days, until)
            step.recorded_at = (
                shipped
                if step.operation.startswith("dispatch:")
                else back(step.recorded_at, delta, days, until)
            )

    def past_slot(self, db: Session, order_id: UUID, done: datetime) -> None:
        """The pickup time the goods left at, so the real ones ahead stay free."""
        appointment = db.get_one(Appointment, order_id)
        opens = done.replace(minute=0)
        store = db.get_one(PickupSlot, appointment.slot_id).store_id
        slot = db.scalar(
            select(PickupSlot).where(
                PickupSlot.store_id == store, PickupSlot.starts_at == opens
            )
        )
        if slot is None:
            slot = PickupSlot(
                store_id=store,
                starts_at=opens,
                ends_at=opens + timedelta(hours=2),
                capacity=pickup_capacity,
            )
            db.add(slot)
            db.flush()
        appointment.slot_id = slot.id

    def refund(self, buyer: TestClient, order_id: UUID, key: str) -> None:
        detail = buyer.get(f"/api/orders/{order_id}").json()
        # No revision: the request must stay the same for a rerun to replay it.
        claim = self.post(
            buyer,
            f"/api/orders/{order_id}/returns",
            key,
            {
                "unit_ids": [detail["units"][0]["id"]],
                "reason": "Dữ liệu demo: đổi ý, hàng chưa dùng",
            },
        )["claim_ids"][0]
        admin = self.staff(None)
        desk = f"/api/admin/orders/{order_id}"
        for action in ("approve", "receive", "settle"):
            self.post(
                admin,
                f"{desk}/returns/{claim}",
                f"{key}-{action}",
                {
                    "action": action,
                    "condition": "saleable",
                    "verified_issue": "unused",
                    "reason": "Dữ liệu demo: hàng chưa dùng",
                },
            )
        refund = admin.get(desk).json()["cash_refunds"][0]
        # The payment worker may get there first; a second submit changes nothing.
        submit_refund(self.engine, NoProviderCalls(), UUID(refund["id"]))
        self.post(
            admin,
            f"{desk}/cash/refunds/{refund['id']}/pay",
            f"{key}-pay",
            {"amount_minor": refund["amount_minor"]},
        )

    # Workshop -------------------------------------------------------------

    def run_booking(self, number: int) -> str | None:
        """What this run did to the booking: added, taken, full or nothing."""
        key = f"demo-activity-booking-{number:02}"
        # Two per customer at most: the shop allows two open assessments each.
        customer = number % customer_count + 1
        email = customer_email(customer)
        with Session(self.engine) as db:
            keyed = select(Assessment.booking_id).where(Assessment.request_key == key)
            if db.scalar(
                keyed.where(
                    by(Assessment.principal, email),
                    Assessment.request_data["contact"].astext == email,
                )
            ):
                return None
            if db.scalar(keyed.limit(1)):
                return "taken"
            service = db.get(Service, "repair-assessment")
            assert service is not None
            today = database_time(db).astimezone(local_time).date()
        buyer = self.customer(customer)
        store = store_codes[number % 2]
        day = today + timedelta(days=2 + number % 14)
        starts = datetime.combine(day, time(9 + number // 14 * 2), local_time)
        done = buyer.post(
            "/api/bookings/assessments",
            headers={**self.headers, "Idempotency-Key": key},
            json={
                "store_id": self.stores[store],
                "starts_at": starts.isoformat(),
                "service_revision": service.revision,
            },
        )
        if done.status_code == 409 and done.json()["detail"]["code"] == (
            "workshop_unavailable"
        ):
            return "full"
        assert done.status_code in (200, 201), done.text
        return "added"


def real_rows(db: Session) -> str | None:
    """What anyone but the demo people has made here, if anything."""
    email = func.lower(Order.snapshot["contact"]["email"].astext)
    real = func.coalesce(email, "").not_like(f"%@{demo_activity_domain}")
    if db.scalar(select(Order.id).where(real).limit(1)) is not None:
        return "orders"
    demo = select(User.id).where(
        func.lower(User.email).like(f"%@{demo_activity_domain}")
    )
    owners: tuple[tuple[str, Mapped[Any]], ...] = (
        ("workshop bookings", Assessment.principal),
        ("support chats", SupportThread.customer_id),
        ("trade-ins", TradeIn.user_id),
    )
    for name, owner in owners:
        # A chat without an account belongs to an order, checked above.
        if db.scalar(select(owner).where(owner.not_in(demo)).limit(1)) is not None:
            return name
    return None


def first_end(db: Session) -> date | None:
    """The end day of the first run, so a rerun on a later day keeps its plan."""
    opened = db.scalar(
        select(func.min(User.created_at)).where(
            func.lower(User.email).in_(staff_emails.values())
        )
    )
    if opened is None:
        return None
    return opened.astimezone(local_time).date() + staff_before + timedelta(weeks=weeks)


def first_mismatch(db: Session, history: History) -> str | None:
    """The first demo receipt or order here that this plan would not have made."""
    receipts = {receipt_reason(row): row.units for row in history.receipts}
    received = {
        reason: units
        for reason, units in db.execute(
            select(DeskStockMovement.reason, DeskStockMovement.delta)
            .join(User, User.id == DeskStockMovement.actor_id)
            .where(
                func.lower(User.email).in_(staff_emails.values()),
                DeskStockMovement.action == "receive",
                DeskStockMovement.reason.startswith(receipt_prefix),
            )
            .order_by(DeskStockMovement.reason)
        )
    }
    for reason, units in received.items():
        if receipts.get(reason) != units:
            return reason
    plans = {
        plan.key: (customer_email(plan.customer), plan.method, plan.basket)
        for plan in history.orders
    }
    ordered = db.execute(
        select(
            Order.request_key, func.lower(User.email), Payment.method, Order.snapshot
        )
        .join(User, User.id == Order.principal)
        .join(Payment, Payment.order_id == Order.id)
        .where(
            func.lower(User.email).like(f"%@{demo_activity_domain}"),
            Order.request_key.startswith("demo-activity-order-"),
        )
        .order_by(Order.request_key)
    ).all()
    for key, email, method, snapshot in ordered:
        # The cart as it was ordered: a size exchange adds order lines later.
        basket = {line["sku"]: line["quantity"] for line in snapshot["cart"]["lines"]}
        if plans.get(key) != (email, method, basket):
            return key
    # Every receipt is written before the first order.
    if ordered:
        return next((reason for reason in receipts if reason not in received), None)
    return None


def seed_views(
    engine: Engine, history: History, until: date, seed: int = default_seed
) -> int:
    """Simulated views, marked demo, for the days the popular sort reads before `until`.

    Each product draws from its own seed, so a rerun adds nothing and changes nothing.
    """
    ordered = Counter(sku for plan in history.orders for sku in plan.basket)
    with Session(engine) as db, db.begin():
        products: dict[int, str] = {}
        orders: Counter[int] = Counter()
        for product_id, slug, sku in db.execute(
            select(Product.id, Product.slug, Variant.sku)
            .join(Variant, Variant.product_id == Product.id)
            .where(Product.lifecycle == "active", ~Variant.archived)
        ):
            products[product_id] = slug
            orders[product_id] += ordered[sku]
        rows = []
        for product_id, slug in products.items():
            rng = Random(f"demo-views:{seed}:{slug}")
            # What sells is looked at more, and some goods draw looks without sales.
            interest = rng.uniform(1, 8) + orders[product_id]
            for ago in range(1, recent_days + 1):
                views = round(rng.uniform(0, 2) * interest)
                if views:
                    rows.append(
                        {
                            "day": until - timedelta(days=ago),
                            "product_id": product_id,
                            "demo": True,
                            "views": views,
                        }
                    )
        return len(
            db.scalars(
                insert(ProductView)
                .on_conflict_do_nothing()
                .returning(ProductView.product_id),
                rows,
            ).all()
        )


def seed_activity(
    engine: Engine,
    until: date | None = None,
    seed: int = default_seed,
    orders: int = default_orders,
) -> tuple[dict[str, int], list[str], list[str], list[str]]:
    """Counts of what was added or finished, the orders left half done, the keys
    skipped because a row the seed did not make already uses them, and the
    bookings skipped because their workshop time is full or closed."""
    from tori.demo_life import Life
    from tori.demo_reviews import add_reviews, plan_reviews
    from tori.main import app

    # Cash is the only payment that needs no provider; this process only.
    os.environ["TORI_CASH_ENABLED"] = "1"
    with Session(engine) as db:
        today = database_time(db).astimezone(local_time).date()
        ends = first_end(db)
    if ends is not None and ends > today:
        raise SystemExit(
            "This database was filled by an older version of the demo activity. Its "
            "ledgers can't be rewritten, so nothing was changed: the new history "
            "needs a fresh database (see DEPLOY.md)."
        )
    if ends is not None and until not in (None, ends):
        raise SystemExit(
            f"This database already has a demo history that ends on {ends}, "
            "so nothing was changed."
        )
    until = until or ends or today
    if until > today:
        raise SystemExit(f"The history can't end after today, {today}.")
    history = plan_history(engine, until, seed, orders)
    with Session(engine) as db:
        mismatch = first_mismatch(db, history)
    if mismatch is not None:
        raise SystemExit(
            f"The demo history in this database does not match --seed {seed}, "
            f"--orders {orders} and the products now on sale (first difference: "
            f"{mismatch}), so nothing was changed. Use the --seed and --orders of the "
            "first run; if the catalogue changed since then, it can't be continued."
        )
    activity = Activity(engine, app, history)
    added = {
        "stock_moves": 0,
        "orders": 0,
        "resumed": 0,
        "expired": 0,
        "bookings": 0,
        "view_days": seed_views(engine, history, until, seed),
    }
    stuck: list[str] = []
    taken: list[str] = []
    full: list[str] = []
    for receipt in history.receipts:
        added["stock_moves"] += activity.receive(receipt)
    for index, plan in enumerate(history.orders):
        result = activity.run_order(plan, index)
        if result == "added":
            added["orders"] += 1
        elif result in ("resumed", "expired"):
            added[result] += 1
        elif result == "stuck":
            stuck.append(plan.key)
        elif result == "taken":
            taken.append(plan.key)
    with Session(engine) as db:
        workshop = db.get_one(Service, "repair-assessment").active
    if not workshop:
        print(
            "The service repair-assessment is switched off, so no workshop bookings "
            "and no repairs; a rerun with it switched on adds them."
        )
    for number in range(1, booking_count + 1) if workshop else ():
        booked = activity.run_booking(number)
        if booked == "added":
            added["bookings"] += 1
        elif booked == "taken":
            taken.append(f"demo-activity-booking-{number:02}")
        elif booked == "full":
            full.append(f"demo-activity-booking-{number:02}")
    life = Life(activity, history.orders, moment(until, 0), orders)
    followed, stopped = life.run(workshop)
    added["reviews"] = add_reviews(
        engine, plan_reviews(engine, history, seed, orders), moment(until, 0)
    )
    return added | followed, stuck + stopped, taken, full
