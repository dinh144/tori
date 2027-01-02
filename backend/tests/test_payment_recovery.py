import json
import os
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from datetime import timedelta
from threading import Barrier
from typing import Any
from urllib.parse import parse_qs, urlsplit
from uuid import UUID, uuid4

import pytest
import stripe
import test_checkout
from alembic.config import Config
from alembic.migration import MigrationContext
from alembic.operations import Operations
from alembic.script import ScriptDirectory
from fastapi.testclient import TestClient
from sqlalchemy import Engine, func, select, text, update
from sqlalchemy.orm import Session
from test_cash import cash_headers, pickup_order, sign_in
from test_checkout import (
    FakeStripe,
    add_code,
    headers,
    make_overdue,
    origin,
    pay_request,
    pickup_slot,
    staff_login,
)

from tori import payments
from tori.account_deletion import blockers
from tori.aftercare import capture_for_refund, reserve_refund
from tori.db import database_engine
from tori.held_refunds import refund_provider
from tori.main import app
from tori.models import (
    CaptureDecision,
    EventInbox,
    Hold,
    Inventory,
    Order,
    OutboxJob,
    Payment,
    Refund,
    RefundAttempt,
    StockMovement,
    User,
    Variant,
)
from tori.orders import close_without_capture, decide_capture
from tori.payments import (
    SessionObservation,
    SessionWork,
    Work,
    apply_observation,
    claim_work,
    payment_tick,
    record_check,
    run_one,
)
from tori.rates import database_time
from tori.refunds import (
    ChargeSnapshot,
    ProviderRefund,
    RefundStatus,
    apply_remote,
    lease_refund,
    observe_charge,
    prepare_submission,
    refund_tick,
    submit_refund,
)
from tori.stripe_adapter import StripeAdapter

pytestmark = pytest.mark.skipif(
    "TORI_TEST_DATABASE_URL" not in os.environ,
    reason="Set TORI_TEST_DATABASE_URL to a migrated disposable PostgreSQL database",
)
checkout_data = test_checkout.checkout_data
full_cap = test_checkout.full_cap
stripe_fake = test_checkout.stripe_fake
Data = tuple[TestClient, str, list[int]]
price = 6_500_125


@pytest.fixture(autouse=True)
def more_stock(checkout_data: Data) -> None:
    with Session(database_engine()) as db, db.begin():
        variant = select(Variant.id).where(Variant.sku == checkout_data[1])
        db.execute(
            update(Inventory).where(Inventory.variant_id.in_(variant)).values(on_hand=5)
        )


def card_body(data: Data) -> dict[str, str | int]:
    client, sku, stores = data
    slot = pickup_slot(stores[0])
    return pay_request(client, sku, 1, pickup_store_id=stores[0], pickup_slot_id=slot)


def place(data: Data) -> UUID:
    client, body = data[0], card_body(data)
    response = client.post(
        "/api/orders", headers={**headers, "Idempotency-Key": uuid4().hex}, json=body
    )
    assert response.status_code == 201, response.text
    return UUID(response.json()["order_id"])


def refund_for(data: Data, *amounts: int, prefix: str = "") -> tuple[str, list[UUID]]:
    order_id, intent = place(data), f"pi_{uuid4().hex}"
    ids = [UUID(prefix + uuid4().hex[len(prefix) :]) for _ in amounts]
    with Session(database_engine()) as db, db.begin():
        assert decide_capture(db, order_id, intent, price, "VND") == "sale"
        db.add_all(
            Refund(
                id=refund_id,
                order_id=order_id,
                intent_id=intent,
                operation=uuid4().hex,
                amount_minor=amount,
            )
            for refund_id, amount in zip(ids, amounts, strict=True)
        )
    return intent, ids


def held(order_id: UUID) -> set[str]:
    with Session(database_engine()) as db:
        return set(db.scalars(select(Hold.state).where(Hold.order_id == order_id)))


def order_and_payment(order_id: UUID) -> tuple[Order, Payment]:
    with Session(database_engine(), expire_on_commit=False) as db:
        order, payment = db.get(Order, order_id), db.get(Payment, order_id)
        assert order is not None and payment is not None
        return order, payment


def due_now(order_id: UUID) -> None:
    with Session(database_engine()) as db, db.begin():
        now = database_time(db)
        db.execute(
            update(OutboxJob)
            .where(OutboxJob.order_id == order_id)
            .values(next_run_at=now)
        )
        db.execute(
            update(Payment)
            .where(Payment.order_id == order_id)
            .values(last_checked_at=None)
        )


def age_payment(order_id: UUID) -> None:
    with Session(database_engine()) as db, db.begin():
        payment = db.get(Payment, order_id)
        assert payment is not None and payment.first_sent_at is not None
        payment.first_sent_at -= timedelta(hours=23)
    due_now(order_id)


class RefundProvider:
    """Idempotent like Stripe: one refund per key, whatever the number of sends."""

    def __init__(self) -> None:
        self.refunds: dict[str, ProviderRefund] = {}
        self.sent: list[str] = []
        self.disputed: set[str] = set()
        self.status: RefundStatus = "succeeded"
        self.listed = True
        self.after_submit: Callable[[], None] = lambda: None

    def check_charge(self, intent_id: str) -> ChargeSnapshot:
        found = tuple(self.refunds.values()) if self.listed else ()
        return ChargeSnapshot(
            intent_id, "VND", price, intent_id in self.disputed, found
        )

    def submit(self, intent_id: str, amount_minor: int, key: str) -> ProviderRefund:
        self.sent.append(key)
        refund = self.refunds.setdefault(
            key, ProviderRefund(f"re_{uuid4().hex}", key, amount_minor, self.status)
        )
        self.after_submit()
        return refund


def refund_state(refund_id: UUID) -> tuple[str, str | None]:
    with Session(database_engine()) as db:
        refund = db.get(Refund, refund_id)
        assert refund is not None
        return refund.status, refund.review_reason


def pass_time(refund_id: UUID, passed: timedelta) -> None:
    """Move the refund's clock marks back, as if this much time had passed."""
    with Session(database_engine()) as db, db.begin():
        db.execute(
            update(Refund)
            .where(Refund.id == refund_id)
            .values(next_attempt_at=Refund.next_attempt_at - passed)
        )
        db.execute(
            update(RefundAttempt)
            .where(RefundAttempt.refund_id == refund_id)
            .values(first_sent_at=RefundAttempt.first_sent_at - passed)
        )


def test_refused_refund_waits_longer_each_time_and_is_then_held(
    checkout_data: Data,
) -> None:
    client, _, _ = checkout_data
    provider, engine = RefundProvider(), database_engine()
    provider.status = "failed"
    intent, [refund_id] = refund_for(checkout_data, price)

    def later(**passed: int) -> int:
        """How many refunds were sent in total after this much more time."""
        pass_time(refund_id, timedelta(**passed))
        refund_tick(engine, provider)
        refund_tick(engine, provider)
        return len(provider.sent)

    assert later() == 1
    assert refund_state(refund_id) == ("due", None)
    assert later(minutes=9) == 1
    assert later(minutes=1) == 2
    assert later(minutes=10) == 2
    assert refund_state(refund_id) == ("due", None)
    assert later(minutes=50) == 3
    assert refund_state(refund_id) == ("needs_review", "refund_refused")
    assert later(days=40) == 3

    # A late event changes nothing, not even one with an older, better status.
    for status in ("failed", "succeeded"):
        for key, refund in provider.refunds.items():
            provider.refunds[key] = replace(refund, status=status)
        with Session(engine) as db, db.begin():
            observe_charge(db, provider.check_charge(intent))
        assert refund_state(refund_id) == ("needs_review", "refund_refused")
        assert later(days=1) == 3
        assert refund_state(refund_id) == ("needs_review", "refund_refused")

    staff_login(client, None)
    with Session(engine) as db:
        order_id = db.get_one(Refund, refund_id).order_id
    detail = client.get(f"/api/admin/orders/{order_id}").json()
    assert detail["payment_reviews"] == ["refund_refused"]
    assert detail["refunds"] == [
        {
            "amount_minor": price,
            "status": "needs_review",
            "includes_delivery_fee": False,
        }
    ]


def test_refund_that_succeeds_after_one_refusal_pays_once(checkout_data: Data) -> None:
    provider, engine = RefundProvider(), database_engine()
    provider.status = "failed"
    _, [refund_id] = refund_for(checkout_data, price)
    refund_tick(engine, provider)
    provider.status = "succeeded"
    for _ in range(3):
        pass_time(refund_id, timedelta(hours=1))
        refund_tick(engine, provider)
        assert refund_state(refund_id) == ("succeeded", None)
    assert [row.status for row in provider.refunds.values()] == ["failed", "succeeded"]
    assert len(provider.sent) == 2


def test_refund_refused_many_times_before_the_limit_is_held_without_another_send(
    checkout_data: Data,
) -> None:
    provider, engine = RefundProvider(), database_engine()
    _, [refund_id] = refund_for(checkout_data, price)
    with Session(engine) as db, db.begin():
        db.add_all(
            RefundAttempt(
                key=f"tori-refund:{refund_id}:{generation}",
                refund_id=refund_id,
                generation=generation,
                first_sent_at=database_time(db),
                provider_refund_id=f"re_{uuid4().hex}",
                status="failed",
            )
            for generation in range(1, 41)
        )
    refund_tick(engine, provider)
    assert refund_state(refund_id) == ("needs_review", "refund_refused")
    assert not provider.sent


@pytest.mark.parametrize("status", ["succeeded", "failed"])
def test_crash_or_second_worker_at_the_last_attempt_sends_it_once(
    checkout_data: Data, status: RefundStatus
) -> None:
    class Crash(BaseException):
        pass

    provider, engine = RefundProvider(), database_engine()
    provider.status = "failed"
    _, [refund_id] = refund_for(checkout_data, price)
    for _ in range(2):
        submit_refund(engine, provider, refund_id)
        pass_time(refund_id, timedelta(hours=1))
    assert len(provider.sent) == 2
    provider.status = status
    both = Barrier(2)

    def crash() -> None:
        raise Crash

    def worker() -> None:
        both.wait(timeout=5)
        submit_refund(engine, provider, refund_id)

    provider.after_submit = crash
    with ThreadPoolExecutor(max_workers=2) as pool:
        runs = [pool.submit(worker) for _ in range(2)]
        # The loser finds the lease taken, or later finds the refund at Stripe.
        crashes = [run.exception(timeout=10) for run in runs]
    assert sum(isinstance(error, Crash) for error in crashes) == 1
    provider.after_submit = lambda: None
    for _ in range(3):
        submit_refund(engine, provider, refund_id)
        pass_time(refund_id, timedelta(days=1))
    assert refund_state(refund_id) == (
        ("succeeded", None)
        if status == "succeeded"
        else ("needs_review", "refund_refused")
    )
    assert len(provider.sent) == len(provider.refunds) == 3


def test_blocked_refunds_do_not_starve_later_ones(checkout_data: Data) -> None:
    provider, engine = RefundProvider(), database_engine()
    disputed, stuck = refund_for(checkout_data, *[1] * 10, prefix="00000000")
    provider.disputed.add(disputed)
    _, [waiting] = refund_for(checkout_data, 100, prefix="ffffffff")
    refund_tick(engine, provider, limit=10)
    refund_tick(engine, provider, limit=10)
    assert refund_state(waiting) == ("succeeded", None)
    assert {refund_state(row) for row in stuck} == {("blocked", "dispute_open")}

    # A blocked refund is still rechecked, so a won dispute lets it continue.
    provider.disputed.clear()
    provider.refunds.clear()
    with Session(engine) as db, db.begin():
        db.execute(
            update(Refund)
            .where(Refund.id == stuck[0])
            .values(next_attempt_at=database_time(db))
        )
    refund_tick(engine, provider, limit=10)
    assert refund_state(stuck[0]) == ("succeeded", None)


def test_unknown_refund_outcome_goes_to_review_and_is_never_resent(
    checkout_data: Data,
) -> None:
    client, _, _ = checkout_data
    provider, engine = RefundProvider(), database_engine()
    _, [refund_id] = refund_for(checkout_data, price)

    def lose_response() -> None:
        raise TimeoutError

    provider.after_submit = lose_response
    provider.listed = False
    submit_refund(engine, provider, refund_id)
    with Session(engine) as db, db.begin():
        attempt = db.scalar(
            select(RefundAttempt).where(RefundAttempt.refund_id == refund_id)
        )
        refund = db.get(Refund, refund_id)
        assert attempt is not None and attempt.status == "sending"
        assert refund is not None
        attempt.first_sent_at -= timedelta(hours=23)
        order_id = refund.order_id
    for _ in range(2):
        submit_refund(engine, provider, refund_id)
        assert refund_state(refund_id) == ("needs_review", "refund_outcome_unknown")
    assert len(provider.sent) == 1
    staff_login(client, None)
    first = client.get("/api/admin/orders").json()
    assert str(order_id) in {row["id"] for row in first}
    detail = client.get(f"/api/admin/orders/{order_id}").json()
    assert detail["payment_reviews"] == ["refund_outcome_unknown"]

    # Provider evidence settles it without another send.
    provider.listed = True
    submit_refund(engine, provider, refund_id)
    assert refund_state(refund_id) == ("succeeded", None)
    assert len(provider.sent) == 1


def test_pending_full_refund_is_not_counted_twice(checkout_data: Data) -> None:
    provider, engine = RefundProvider(), database_engine()
    provider.status = "pending"
    _, [refund_id] = refund_for(checkout_data, price)
    for _ in range(3):
        submit_refund(engine, provider, refund_id)
        assert refund_state(refund_id) == ("checking", None)
    assert len(provider.sent) == 1


def test_known_refund_that_disappears_is_reviewed_and_not_resent(
    checkout_data: Data,
) -> None:
    provider, engine = RefundProvider(), database_engine()
    provider.status = "pending"
    _, [missing, later] = refund_for(checkout_data, 100, 200)
    submit_refund(engine, provider, missing)
    provider.listed = False
    submit_refund(engine, provider, missing)
    submit_refund(engine, provider, later)
    assert refund_state(missing) == ("needs_review", "provider_refund_missing")
    assert refund_state(later) == ("blocked", "other_refund_in_review")
    submit_refund(engine, provider, missing)
    assert len(provider.sent) == 1

    # The README recovery: forget the lost reference, then refund with the same key.
    [key] = provider.sent
    with Session(engine) as db, db.begin():
        attempt = db.get(RefundAttempt, key)
        assert attempt is not None
        attempt.provider_refund_id = None
    submit_refund(engine, provider, missing)
    assert refund_state(missing) == ("needs_review", "provider_refund_missing")
    assert len(provider.sent) == 1
    provider.refunds = {key: ProviderRefund(f"re_{uuid4().hex}", key, 100, "succeeded")}
    provider.listed, provider.status = True, "succeeded"
    submit_refund(engine, provider, missing)
    submit_refund(engine, provider, later)
    assert refund_state(missing) == refund_state(later) == ("succeeded", None)
    assert len(provider.sent) == 2


@pytest.mark.parametrize("oldest_first", [True, False])
@pytest.mark.parametrize("first_status", ["succeeded", "pending"])
def test_manual_replacement_of_a_failed_and_lost_refund_counts_once(
    checkout_data: Data, first_status: RefundStatus, oldest_first: bool
) -> None:
    provider, engine = RefundProvider(), database_engine()
    provider.status = "failed"
    intent, [refund_id] = refund_for(checkout_data, 100)
    submit_refund(engine, provider, refund_id)
    pass_time(refund_id, timedelta(minutes=10))
    submit_refund(engine, provider, refund_id)
    first, second = provider.sent
    failed = provider.refunds[first]
    del provider.refunds[second]

    def check(expected: tuple[str, str | None]) -> None:
        """Neither a webhook nor the worker may send anything more."""
        with Session(engine) as db, db.begin():
            observe_charge(db, provider.check_charge(intent))
        submit_refund(engine, provider, refund_id)
        assert refund_state(refund_id) == expected
        assert provider.sent == [first, second]

    submit_refund(engine, provider, refund_id)
    check(("needs_review", "provider_refund_missing"))
    with Session(engine) as db, db.begin():
        attempt = db.get(RefundAttempt, second)
        assert attempt is not None
        attempt.provider_refund_id = None
    check(("needs_review", "provider_refund_missing"))

    replacement = ProviderRefund(f"re_{uuid4().hex}", second, 100, first_status)
    listing = [(first, failed), (second, replacement)]
    provider.refunds = dict(listing if oldest_first else reversed(listing))
    if first_status == "pending":
        check(("checking", None))
        provider.refunds[second] = replace(replacement, status="succeeded")
    check(("succeeded", None))
    check(("succeeded", None))
    with Session(engine) as db:
        assert db.scalars(
            select(RefundAttempt.status)
            .where(RefundAttempt.refund_id == refund_id)
            .order_by(RefundAttempt.generation)
        ).all() == ["failed", "succeeded"]


def test_older_success_does_not_hide_that_the_same_refund_failed(
    checkout_data: Data,
) -> None:
    provider, engine = RefundProvider(), database_engine()
    provider.status = "failed"
    intent, [refund_id] = refund_for(checkout_data, 100)
    submit_refund(engine, provider, refund_id)
    [(key, failed)] = provider.refunds.items()
    provider.refunds[key] = replace(failed, status="succeeded")
    with Session(engine) as db, db.begin():
        observe_charge(db, provider.check_charge(intent))
    assert refund_state(refund_id) == ("due", None)


@pytest.mark.parametrize("later", ["failed", "canceled"])
def test_refund_that_fails_after_success_is_held_until_staff_close_it(
    checkout_data: Data, stripe_fake: FakeStripe, later: RefundStatus
) -> None:
    client, sku, _ = checkout_data
    sign_in(client, email=f"{sku}@example.test")
    provider, engine = RefundProvider(), database_engine()
    intent, [refund_id] = refund_for(checkout_data, price)
    with Session(engine) as db:
        order_id = db.get_one(Refund, refund_id).order_id

    class Events(RefundProvider):
        """The same refunds, with the lookup that an event needs."""

        check_charge = provider.check_charge

        def refund_event_intent(self, kind: str, object_id: str) -> str:
            assert object_id == "re_event"
            return intent

    def event(kind: str) -> None:
        raw, signature = stripe_fake.fixture("re_event", kind, f"evt_{uuid4().hex}")
        for _ in range(2):
            assert (
                client.post(
                    "/api/webhooks/stripe", content=raw, headers=signature
                ).status_code
                == 204
            )
        assert run_one(engine, stripe_fake, inbox=True, refunds=Events())
        # Stripe repeats an event, but Tori works on it once.
        assert not run_one(engine, stripe_fake, inbox=True, refunds=Events())

    def report(status: RefundStatus) -> None:
        for key, refund in provider.refunds.items():
            provider.refunds[key] = replace(refund, status=status)

    with TestClient(app, base_url=origin, client=(f"admin-{sku}", 5000)) as admin:
        staff_login(admin, None)

        def refunded() -> int:
            rows = admin.get("/api/admin/revenue").json()
            return sum(
                int(row["settled_sale_refunds_minor"])
                for row in rows
                if row["currency"] == "VND"
            )

        def expect(status: str, reason: str | None) -> None:
            """Every page agrees, and time and the worker change nothing."""
            for _ in range(3):
                assert refund_state(refund_id) == (status, reason)
                order = client.get(f"/api/orders/{order_id}").json()
                desk = admin.get(f"/api/admin/orders/{order_id}").json()
                assert [row["status"] for row in order["refunds"]] == [status]
                assert [row["status"] for row in desk["refunds"]] == [status]
                assert desk["payment_reviews"] == ([reason] if reason else [])
                done = status == "succeeded"
                assert refunded() == before + (price if done else 0)
                with Session(engine) as db:
                    user = db.scalars(
                        select(User).where(User.email == f"{sku}@example.test")
                    ).one()
                    assert ("pending_refund" in blockers(db, user)) == (not done)
                pass_time(refund_id, timedelta(days=1))
                refund_tick(engine, provider)
                assert len(provider.sent) == 1

        before = refunded()
        refund_tick(engine, provider)
        expect("succeeded", None)
        report(later)
        event("refund.updated")
        expect("needs_review", "refund_bounced")
        event("refund.failed")
        expect("needs_review", "refund_bounced")
        # A read from before the failure arrives last.
        report("succeeded")
        event("refund.updated")
        expect("needs_review", "refund_bounced")
        # A dispute covers the reason for a while; its end must not send again.
        report(later)
        provider.disputed.add(intent)
        event("charge.dispute.created")
        expect("blocked", "dispute_open")
        assert close_by_hand(refund_id, provider) == 0
        provider.disputed.clear()
        event("charge.dispute.closed")
        pass_time(refund_id, timedelta(days=1))
        refund_tick(engine, provider)
        expect("needs_review", "refund_bounced")

        assert close_by_hand(refund_id, provider) == 1
        expect("succeeded", None)
        event("refund.failed")
        expect("succeeded", None)


def close_by_hand(refund_id: UUID, provider: RefundProvider) -> int:
    """Follow the README before staff pay the customer: how many refunds it closed."""
    page = "/api/admin/refunds"
    app.dependency_overrides[refund_provider] = lambda: provider
    try:
        with TestClient(app, base_url=origin) as admin:
            staff_login(admin, None)
            rows = admin.get(page).json()
            may_close = [
                row["amount_minor"]
                for row in rows
                if row["id"] == str(refund_id) and row["can_settle"]
            ]
            answer = admin.post(
                f"{page}/{refund_id}/paid-by-hand",
                headers=cash_headers(uuid4().hex),
                json={"amount_minor": price, "reason": "Bank transfer"},
            )
    finally:
        app.dependency_overrides.pop(refund_provider)
    if may_close:
        assert may_close == [price] and answer.status_code == 200, answer.text
    else:
        assert answer.json()["detail"]["code"] == "refund_not_held"
    return len(may_close)


def test_refund_that_tori_may_still_send_cannot_be_closed_by_hand(
    checkout_data: Data,
) -> None:
    provider, engine = RefundProvider(), database_engine()
    intent, [refund_id] = refund_for(checkout_data, price)
    provider.disputed.add(intent)
    assert close_by_hand(refund_id, provider) == 0
    assert refund_state(refund_id) == ("due", None)
    refund_tick(engine, provider)
    assert close_by_hand(refund_id, provider) == 0
    assert refund_state(refund_id) == ("blocked", "dispute_open")
    provider.disputed.clear()
    pass_time(refund_id, timedelta(days=1))
    refund_tick(engine, provider)
    assert refund_state(refund_id) == ("succeeded", None)
    assert len(provider.sent) == 1


def test_refund_repaid_by_hand_after_three_refusals_stays_closed(
    checkout_data: Data,
) -> None:
    provider, engine = RefundProvider(), database_engine()
    provider.status = "failed"
    intent, [refund_id] = refund_for(checkout_data, price)
    for _ in range(4):
        refund_tick(engine, provider)
        pass_time(refund_id, timedelta(days=1))
    assert refund_state(refund_id) == ("needs_review", "refund_refused")
    assert close_by_hand(refund_id, provider) == 1
    # A second person who runs the same steps gets no permission to pay.
    assert close_by_hand(refund_id, provider) == 0
    for _ in range(3):
        with Session(engine) as db, db.begin():
            observe_charge(db, provider.check_charge(intent))
        refund_tick(engine, provider)
        pass_time(refund_id, timedelta(days=1))
        assert refund_state(refund_id) == ("succeeded", None)
    assert len(provider.sent) == 3


@pytest.mark.parametrize("listed", [True, False])
def test_crash_after_a_successful_refund_never_refunds_twice(
    checkout_data: Data, listed: bool
) -> None:
    class Crash(BaseException):
        pass

    provider, engine = RefundProvider(), database_engine()
    _, [refund_id] = refund_for(checkout_data, price)

    def crash() -> None:
        raise Crash

    provider.after_submit = crash
    with pytest.raises(Crash):
        submit_refund(engine, provider, refund_id)
    provider.after_submit = lambda: None
    # Stripe may not list the refund yet; the repeated send must reuse the key.
    provider.listed = listed
    submit_refund(engine, provider, refund_id)
    assert refund_state(refund_id) == ("succeeded", None)
    assert len(provider.refunds) == 1
    assert len(provider.sent) == (1 if listed else 2) and len(set(provider.sent)) == 1


def test_two_refund_workers_send_one_refund(checkout_data: Data) -> None:
    provider, engine = RefundProvider(), database_engine()
    _, [refund_id] = refund_for(checkout_data, price)
    both = Barrier(2)

    def worker() -> None:
        both.wait(timeout=5)
        refund_tick(engine, provider)

    with ThreadPoolExecutor(max_workers=2) as pool:
        for running in [pool.submit(worker) for _ in range(2)]:
            running.result(timeout=10)
    assert refund_state(refund_id) == ("succeeded", None)
    assert len(provider.refunds) == 1 and len(set(provider.sent)) == 1


def test_worker_that_outlives_its_lease_does_not_open_a_second_session(
    checkout_data: Data, stripe_fake: FakeStripe, monkeypatch: pytest.MonkeyPatch
) -> None:
    engine, order_id = database_engine(), place(checkout_data)
    create = stripe_fake.create

    def slow_create(request: dict[str, Any], key: str) -> SessionObservation:
        result = create(request, key)
        with Session(engine) as db, db.begin():
            job = db.get(OutboxJob, f"create_session:{order_id}")
            assert job is not None
            job.lease_until = database_time(db)
        # The second worker takes over between Stripe's answer and our commit.
        assert run_one(engine, stripe_fake)
        return result

    monkeypatch.setattr(stripe_fake, "create", slow_create)
    assert run_one(engine, stripe_fake)
    assert stripe_fake.creates[order_id] == 1
    with Session(engine) as db:
        job = db.get(OutboxJob, f"create_session:{order_id}")
        assert job is not None and job.status == "done" and job.lease_generation == 2
    order, payment = order_and_payment(order_id)
    assert order.state == "pending" and payment.provider_session_id is not None


@pytest.mark.parametrize("known_session", [True, False])
def test_malformed_record_is_reviewed_without_stopping_the_worker(
    checkout_data: Data,
    stripe_fake: FakeStripe,
    monkeypatch: pytest.MonkeyPatch,
    known_session: bool,
) -> None:
    client, _, _ = checkout_data
    engine = database_engine()
    broken = place(checkout_data)
    if known_session:
        payment_tick(engine, stripe_fake)
    client.cookies.clear()
    healthy = place(checkout_data)
    if known_session:
        due_now(broken)

    def damaged(value: SessionObservation) -> SessionObservation:
        if value.order_id == broken:
            raise ValueError("Invalid Stripe Checkout metadata")
        return value

    create, retrieve = stripe_fake.create, stripe_fake.retrieve
    with monkeypatch.context() as patches:
        patches.setattr(stripe_fake, "create", lambda *a: damaged(create(*a)))
        patches.setattr(stripe_fake, "retrieve", lambda key: damaged(retrieve(key)))
        patches.setattr(stripe_fake, "find", lambda order_id: None)
        payment_tick(engine, stripe_fake)
        order, payment = order_and_payment(broken)
        assert payment.review_reason == "invalid_provider_record"
        assert payment.last_checked_at is not None
        _, other = order_and_payment(healthy)
        assert other.provider_session_id is not None and other.review_reason is None

        # The customer may have paid: the stock stays held after the deadline.
        make_overdue(broken)
        payment_tick(engine, stripe_fake)
        assert order_and_payment(broken)[0].state == "pending"
        assert held(broken) == {"active"}
        assert stripe_fake.creates[broken] == 1
        staff_login(client, None)
        rows = client.get("/api/admin/orders").json()
        assert next(row for row in rows if row["id"] == str(broken))[
            "payment_reviews"
        ] == ["invalid_provider_record"]

    # Once the record reads correctly, the normal expiry path resumes.
    due_now(broken)
    payment_tick(engine, stripe_fake)
    assert order_and_payment(broken)[1].review_reason is None
    payment_tick(engine, stripe_fake)
    order, payment = order_and_payment(broken)
    assert order.state == "closed" and held(broken) == {"released"}


def test_resume_survives_a_malformed_record(
    checkout_data: Data, stripe_fake: FakeStripe, monkeypatch: pytest.MonkeyPatch
) -> None:
    client, _, _ = checkout_data
    order_id = place(checkout_data)
    payment_tick(database_engine(), stripe_fake)

    def malformed(session_id: str) -> SessionObservation:
        raise ValueError("Invalid Stripe Checkout metadata")

    monkeypatch.setattr(stripe_fake, "retrieve", malformed)
    resumed = client.get(f"/api/orders/{order_id}/session")
    assert resumed.json() == {"state": "checking", "client_secret": None}


@pytest.mark.parametrize("review", ["before", "cleared", "during", "expired", None])
def test_resume_only_offers_an_open_session_outside_review(
    checkout_data: Data,
    stripe_fake: FakeStripe,
    monkeypatch: pytest.MonkeyPatch,
    review: str | None,
) -> None:
    client = checkout_data[0]
    engine, order_id = database_engine(), place(checkout_data)
    payment_tick(engine, stripe_fake)
    session = stripe_fake.find(order_id)
    assert session is not None and session.client_secret
    if review in ("before", "cleared"):
        with Session(engine) as db, db.begin():
            record_check(
                db,
                order_id,
                "settlement_mismatch"
                if review == "before"
                else "invalid_provider_record",
            )
    if review == "expired":
        age_payment(order_id)

    def retrieve(session_id: str) -> SessionObservation:
        assert session_id == session.session_id
        if review == "during":
            # A worker can record a mismatch while this open read is in flight.
            with Session(engine) as db, db.begin():
                record_check(db, order_id, "settlement_mismatch")
        if review == "expired":
            return replace(session, status="expired", client_secret=None)
        return session

    path = f"/api/orders/{order_id}/session"
    with monkeypatch.context() as patches:
        patches.setattr(stripe_fake, "retrieve", retrieve)
        resumed = client.get(path)
    assert resumed.status_code == 200
    assert resumed.json() == (
        {"state": "open", "client_secret": session.client_secret}
        if review is None
        else {"state": "checking", "client_secret": None}
    )
    assert order_and_payment(order_id)[1].review_reason == {
        "before": "settlement_mismatch",
        "during": "settlement_mismatch",
        "expired": "payment_unresolved",
    }.get(review or "")
    if review == "cleared":
        assert client.get(path).json() == {
            "state": "open",
            "client_secret": session.client_secret,
        }


def test_review_without_a_session_is_reported_as_checking(checkout_data: Data) -> None:
    client = checkout_data[0]
    order_id = place(checkout_data)
    with Session(database_engine()) as db, db.begin():
        record_check(db, order_id, "invalid_provider_record")

    assert client.get(f"/api/orders/{order_id}/session").json() == {
        "state": "checking",
        "client_secret": None,
    }


def test_session_retry_waits_for_review_to_clear(
    checkout_data: Data, stripe_fake: FakeStripe, monkeypatch: pytest.MonkeyPatch
) -> None:
    engine, order_id = database_engine(), place(checkout_data)

    def lost(request: dict[str, Any], key: str) -> SessionObservation:
        raise TimeoutError

    with monkeypatch.context() as patches:
        patches.setattr(stripe_fake, "create", lost)
        assert run_one(engine, stripe_fake)
    with Session(engine) as db, db.begin():
        record_check(db, order_id, "invalid_provider_record")
    due_now(order_id)
    assert run_one(engine, stripe_fake)
    assert order_id not in stripe_fake.creates


def test_missing_session_is_reviewed_not_recreated_and_can_be_closed_by_hand(
    checkout_data: Data, stripe_fake: FakeStripe, monkeypatch: pytest.MonkeyPatch
) -> None:
    client, _, _ = checkout_data
    engine, order_id = database_engine(), place(checkout_data)
    sent: list[str] = []

    def lost(request: dict[str, Any], key: str) -> SessionObservation:
        sent.append(key)
        raise TimeoutError

    monkeypatch.setattr(stripe_fake, "create", lost)
    payment_tick(engine, stripe_fake)
    make_overdue(order_id)
    payment_tick(engine, stripe_fake)
    order, payment = order_and_payment(order_id)
    assert (order.state, payment.review_reason) == ("checking", None)
    assert held(order_id) == {"released"}
    age_payment(order_id)
    payment_tick(engine, stripe_fake)
    assert order_and_payment(order_id)[1].review_reason == "session_not_found"
    assert sent == [f"tori-session:{order_id}"]

    # The README recovery, after an operator proved that no payment exists.
    with Session(engine) as db, db.begin():
        close_without_capture(db, order_id)
    order, payment = order_and_payment(order_id)
    assert (order.state, payment.review_reason) == ("closed", None)
    staff_login(client, None)
    detail = client.get(f"/api/admin/orders/{order_id}").json()
    assert detail["payment_reviews"] == []


def cancel_hold(client: TestClient, order_id: UUID) -> None:
    answer = client.post(
        f"/api/orders/{order_id}/cancel",
        headers={**headers, "Idempotency-Key": "cancel-hold"},
        json={
            "revision": order_and_payment(order_id)[0].revision,
            "pending_card": True,
        },
    )
    assert answer.status_code == 200, answer.text


def test_cancelling_before_the_session_is_created_frees_the_stock(
    checkout_data: Data, stripe_fake: FakeStripe, monkeypatch: pytest.MonkeyPatch
) -> None:
    engine, order_id = database_engine(), place(checkout_data)
    prepare = payments.prepare_job

    def then_cancelled(engine: Engine, work: Work) -> SessionWork:
        prep = prepare(engine, work)
        if prep.stage == "send":
            cancel_hold(checkout_data[0], order_id)
        return prep

    monkeypatch.setattr(payments, "prepare_job", then_cancelled)
    payment_tick(engine, stripe_fake)
    due_now(order_id)
    payment_tick(engine, stripe_fake)
    order, payment = order_and_payment(order_id)
    assert (order.state, payment.state) == ("closed", "closed")
    assert held(order_id) == {"released"} and stripe_fake.creates == {}
    with Session(engine) as db:
        jobs = db.scalars(select(OutboxJob).where(OutboxJob.order_id == order_id))
        assert {job.kind: job.status for job in jobs}["expire_session"] == "done"


def test_cancelling_while_the_session_is_created_waits_for_its_answer(
    checkout_data: Data, stripe_fake: FakeStripe, monkeypatch: pytest.MonkeyPatch
) -> None:
    engine, order_id = database_engine(), place(checkout_data)
    create = stripe_fake.create

    def slow_create(request: dict[str, Any], key: str) -> SessionObservation:
        cancel_hold(checkout_data[0], order_id)
        # Stripe has no session yet, but the request for one is on its way.
        assert run_one(engine, stripe_fake)
        assert order_and_payment(order_id)[0].state == "checking"
        assert held(order_id) == {"active"}
        return create(request, key)

    monkeypatch.setattr(stripe_fake, "create", slow_create)
    assert run_one(engine, stripe_fake)
    assert held(order_id) == {"active"}
    due_now(order_id)
    payment_tick(engine, stripe_fake)
    assert order_and_payment(order_id)[0].state == "closed"
    assert held(order_id) == {"released"}
    assert [row.status for row in stripe_fake.sessions.values()] == ["expired"]


class StripeHTTP:
    """Answer the Stripe SDK at its HTTP boundary."""

    def __init__(self) -> None:
        self.sessions: dict[str, dict[str, Any]] = {}
        self.create_error: tuple[int, dict[str, str]] | None = None
        self.creates = 0
        self.sent: dict[str, str] = {}
        self.on_expire: Callable[[dict[str, Any]], None] = lambda session: None
        self.broken_list = False

    def request(
        self,
        client: object,
        method: str,
        url: str,
        headers: object,
        post_data: str | None = None,
    ) -> tuple[str, int, dict[str, str]]:
        parts = urlsplit(url)
        path = parts.path.removeprefix("/v1/checkout/sessions").strip("/")
        if method == "post" and path.endswith("/expire"):
            session = self.sessions[path.removesuffix("/expire")]
            self.on_expire(session)
            if session["status"] != "open":
                return self.error(400, {"type": "invalid_request_error"})
            session.update(status="expired")
            return self.reply(session)
        if method == "post":
            self.creates += 1
            if self.create_error is not None:
                return self.error(*self.create_error)
            sent = {key: value[0] for key, value in parse_qs(post_data or "").items()}
            self.sent = sent
            session_id = f"cs_test_{uuid4().hex}"
            self.sessions[session_id] = {
                "id": session_id,
                "object": "checkout.session",
                "livemode": False,
                "mode": sent["mode"],
                "ui_mode": sent["ui_mode"],
                "client_reference_id": sent["client_reference_id"],
                "metadata": {
                    name: sent[f"metadata[{name}]"]
                    for name in ("order_id", "checkout_id", "attempt_id")
                },
                "currency": sent["currency"],
                "amount_total": price,
                "status": "open",
                "payment_status": "unpaid",
                "payment_intent": None,
                "client_secret": "fixture",
            }
            return self.reply(self.sessions[session_id])
        if path:
            return self.reply(self.sessions[path])
        if self.broken_list:
            return self.reply({"object": "list"})
        rows = list(self.sessions.values())
        return self.reply(
            {
                "object": "list",
                "url": "/v1/checkout/sessions",
                "data": rows,
                "has_more": False,
            }
        )

    @staticmethod
    def reply(body: dict[str, Any]) -> tuple[str, int, dict[str, str]]:
        return json.dumps(body), 200, {}

    @staticmethod
    def error(status: int, error: dict[str, str]) -> tuple[str, int, dict[str, str]]:
        return json.dumps({"error": error}), status, {"stripe-should-retry": "false"}

    @staticmethod
    def pay(session: dict[str, Any]) -> None:
        session.update(
            status="complete",
            payment_status="paid",
            payment_intent={
                "id": f"pi_{session['id']}",
                "object": "payment_intent",
                "livemode": False,
                "amount": price,
                "amount_received": price,
                "currency": session["currency"],
                "status": "succeeded",
            },
        )


@pytest.fixture
def stripe_http(monkeypatch: pytest.MonkeyPatch) -> StripeHTTP:
    http = StripeHTTP()
    monkeypatch.setattr(
        stripe.RequestsClient,
        "request",
        lambda client, method, url, headers, post_data=None: http.request(
            client, method, url, headers, post_data
        ),
    )
    return http


def test_rejected_creation_closes_the_order_and_frees_the_cart(
    checkout_data: Data, stripe_http: StripeHTTP
) -> None:
    adapter, engine = StripeAdapter("sk_test_fixture"), database_engine()
    order_id = place(checkout_data)
    stripe_http.create_error = (
        400,
        {
            "type": "invalid_request_error",
            "code": "email_invalid",
            "param": "customer_email",
        },
    )
    payment_tick(engine, adapter)
    order, payment = order_and_payment(order_id)
    assert (order.state, payment.state) == ("closed", "closed")
    assert held(order_id) == {"released"}
    stripe_http.create_error = None
    replacement = place(checkout_data)
    payment_tick(engine, adapter)
    assert order_and_payment(replacement)[1].provider_session_id is not None


def test_cancelling_keeps_the_stock_only_while_a_payment_attempt_may_finish(
    checkout_data: Data, stripe_http: StripeHTTP
) -> None:
    adapter, engine = StripeAdapter("sk_test_fixture"), database_engine()
    order_id = place(checkout_data)
    payment_tick(engine, adapter)
    [session] = stripe_http.sessions.values()
    StripeHTTP.pay(session)
    session.update(status="open", payment_status="unpaid")
    session["payment_intent"].update(status="requires_action", amount_received=0)
    cancel_hold(checkout_data[0], order_id)
    payment_tick(engine, adapter)
    assert session["status"] == "expired"
    assert order_and_payment(order_id)[0].state == "checking"
    assert held(order_id) == {"active"}
    # The attempt failed, and an expired session takes no other one.
    session["payment_intent"]["status"] = "requires_payment_method"
    due_now(order_id)
    payment_tick(engine, adapter)
    order, payment = order_and_payment(order_id)
    assert (order.state, payment.state) == ("closed", "closed")
    assert held(order_id) == {"released"}


def test_legacy_requests_are_sent_with_the_current_name_or_closed_unsent(
    checkout_data: Data, stripe_http: StripeHTTP
) -> None:
    engine = database_engine()
    renamed = place(checkout_data)
    checkout_data[0].cookies.clear()
    without_request = place(checkout_data)
    with Session(engine) as db, db.begin():
        old = db.get(OutboxJob, f"create_session:{renamed}")
        empty = db.get(OutboxJob, f"create_session:{without_request}")
        assert old is not None and empty is not None
        request = dict(old.payload["request"])
        request["payment_method_types"] = request.pop("allowed_payment_method_types")
        old.payload = {**old.payload, "request": request}
        empty.payload = {}
    payment_tick(engine, StripeAdapter("sk_test_fixture"))
    assert "allowed_payment_method_types[0]" in stripe_http.sent
    assert "payment_method_types[0]" not in stripe_http.sent
    assert order_and_payment(renamed)[1].provider_session_id is not None
    assert order_and_payment(without_request)[0].state == "closed"
    assert held(without_request) == {"released"} and stripe_http.creates == 1


def test_ambiguous_creation_keeps_the_order_and_its_stock(
    checkout_data: Data, stripe_http: StripeHTTP
) -> None:
    order_id = place(checkout_data)
    stripe_http.create_error = (500, {"type": "api_error"})
    payment_tick(database_engine(), StripeAdapter("sk_test_fixture"))
    order, payment = order_and_payment(order_id)
    assert (order.state, payment.state) == ("pending", "pending")
    assert held(order_id) == {"active"}


@pytest.mark.parametrize("sold_out", [False, True])
def test_expiry_racing_a_capture_settles_the_payment_once(
    checkout_data: Data, stripe_http: StripeHTTP, sold_out: bool
) -> None:
    _, sku, _ = checkout_data
    adapter, engine = StripeAdapter("sk_test_fixture"), database_engine()
    order_id = place(checkout_data)
    payment_tick(engine, adapter)

    def captured_first(session: dict[str, Any]) -> None:
        stripe_http.pay(session)
        with Session(engine) as db, db.begin():
            if sold_out:
                variant = select(Variant.id).where(Variant.sku == sku)
                db.execute(
                    update(Inventory)
                    .where(Inventory.variant_id.in_(variant))
                    .values(on_hand=0)
                )
            db.add(
                EventInbox(
                    event_id=f"evt_{order_id}",
                    kind="checkout.session.completed",
                    object_id=session["id"],
                )
            )
        # A second worker handles the webhook while the first is still expiring.
        assert run_one(engine, adapter, inbox=True)

    stripe_http.on_expire = captured_first
    make_overdue(order_id)
    payment_tick(engine, adapter)
    payment_tick(engine, adapter)
    order, payment = order_and_payment(order_id)
    assert stripe_http.creates == 1
    with Session(engine) as db:
        assert db.scalars(
            select(CaptureDecision.outcome).where(CaptureDecision.order_id == order_id)
        ).all() == ["reversal" if sold_out else "sale"]
        refunds = db.scalars(
            select(Refund.amount_minor).where(Refund.order_id == order_id)
        ).all()
        consumed = db.scalar(
            select(func.sum(StockMovement.physical_delta)).where(
                StockMovement.order_id == order_id,
                StockMovement.operation == "consume",
            )
        )
    if sold_out:
        assert (order.state, payment.state) == ("closed", "reversal_due")
        assert refunds == [price] and consumed is None
    else:
        assert (order.state, payment.state) == ("kept", "captured")
        assert not refunds and consumed == -1


@pytest.mark.parametrize(
    ("name", "value"),
    [
        ("STRIPE_SECRET_KEY", ""),
        ("STRIPE_SECRET_KEY", "sk_live_fixture"),
        ("STRIPE_LOG", "debug"),
    ],
)
def test_card_orders_need_payment_configuration_but_free_orders_do_not(
    checkout_data: Data,
    full_cap: None,
    monkeypatch: pytest.MonkeyPatch,
    name: str,
    value: str,
) -> None:
    client, sku, stores = checkout_data
    monkeypatch.setenv(name, value)
    body = card_body(checkout_data)
    refused = client.post(
        "/api/orders", headers={**headers, "Idempotency-Key": "card"}, json=body
    )
    assert refused.status_code == 503
    assert refused.json() == {"detail": {"code": "payment_unavailable"}}
    with Session(database_engine()) as db:
        assert (
            db.scalar(
                select(func.count())
                .select_from(Order)
                .where(Order.checkout_id == UUID(str(body["checkout_id"])))
            )
            == 0
        )
    free = pay_request(
        client,
        sku,
        1,
        pickup_store_id=stores[0],
        pickup_slot_id=pickup_slot(stores[0]),
        discount_codes=[add_code(sku)],
    )
    placed = client.post(
        "/api/orders", headers={**headers, "Idempotency-Key": "free"}, json=free
    )
    assert placed.status_code == 201 and placed.json()["state"] == "kept"


def receive(event_id: str, kind: str, object_id: str) -> None:
    with Session(database_engine()) as db, db.begin():
        db.add(EventInbox(event_id=event_id, kind=kind, object_id=object_id))


def test_malformed_payment_intent_lookup_does_not_stop_other_payments(
    checkout_data: Data, stripe_http: StripeHTTP
) -> None:
    adapter, engine = StripeAdapter("sk_test_fixture"), database_engine()
    order_id = place(checkout_data)
    payment_tick(engine, adapter)
    [session] = stripe_http.sessions.values()
    stripe_http.pay(session)
    stripe_http.broken_list = True
    receive(f"evt_a_{order_id}", "payment_intent.succeeded", f"pi_{session['id']}")
    receive(f"evt_b_{order_id}", "checkout.session.completed", session["id"])
    payment_tick(engine, adapter)
    with Session(engine) as db:
        broken = db.get(EventInbox, f"evt_a_{order_id}")
        assert broken is not None and broken.status == "quarantined"
    assert order_and_payment(order_id)[0].state == "kept"


@pytest.mark.parametrize(("tries", "status"), [(5, "pending"), (2880, "quarantined")])
def test_an_event_nobody_can_resolve_stops_after_a_day(
    checkout_data: Data,
    stripe_fake: FakeStripe,
    monkeypatch: pytest.MonkeyPatch,
    tries: int,
    status: str,
) -> None:
    engine, order_id = database_engine(), place(checkout_data)
    receive(f"evt_x_{order_id}", "payment_intent.succeeded", f"pi_x_{order_id}")
    with Session(engine) as db, db.begin():
        db.get_one(EventInbox, f"evt_x_{order_id}").lease_generation = tries

    def unknown(*_: object, **__: object) -> None:
        raise LookupError("no Checkout Session")

    monkeypatch.setattr(stripe_fake, "observe_event", unknown)
    payment_tick(engine, stripe_fake)
    with Session(engine) as db:
        assert db.get_one(EventInbox, f"evt_x_{order_id}").status == status


def test_a_value_the_database_refuses_only_affects_its_own_order(
    checkout_data: Data, stripe_fake: FakeStripe, monkeypatch: pytest.MonkeyPatch
) -> None:
    engine, broken = database_engine(), place(checkout_data)
    checkout_data[0].cookies.clear()
    healthy = place(checkout_data)
    create = stripe_fake.create

    def damaged(request: dict[str, Any], key: str) -> SessionObservation:
        result = create(request, key)
        if result.order_id == broken:
            return replace(result, session_id="cs_test_\x00")
        return result

    monkeypatch.setattr(stripe_fake, "create", damaged)
    monkeypatch.setattr(stripe_fake, "find", lambda order_id: None)
    payment_tick(engine, stripe_fake)
    assert order_and_payment(broken)[1].review_reason == "invalid_provider_record"
    assert order_and_payment(healthy)[1].provider_session_id is not None


@pytest.mark.parametrize("seen_by", ["webhook", "reconciliation"])
@pytest.mark.parametrize("session_status", ["paid", "unpaid"])
@pytest.mark.parametrize(
    "collected", [{"amount_received": price - 1}, {"currency": "usd"}]
)
def test_settled_mismatch_is_reviewed_and_keeps_its_stock(
    checkout_data: Data,
    stripe_http: StripeHTTP,
    collected: dict[str, object],
    session_status: str,
    seen_by: str,
) -> None:
    client, _, _ = checkout_data
    adapter, engine = StripeAdapter("sk_test_fixture"), database_engine()
    order_id = place(checkout_data)
    payment_tick(engine, adapter)
    [session] = stripe_http.sessions.values()
    stripe_http.pay(session)
    session["payment_status"] = session_status
    session["payment_intent"].update(collected)
    if seen_by == "webhook":
        # Reconciliation has just run, so only the event can reveal the mismatch.
        receive(f"evt_{order_id}", "checkout.session.completed", session["id"])
    else:
        due_now(order_id)
    payment_tick(engine, adapter)
    assert order_and_payment(order_id)[1].review_reason == "settlement_mismatch"

    make_overdue(order_id)
    payment_tick(engine, adapter)
    order, payment = order_and_payment(order_id)
    assert (order.state, payment.state) == ("pending", "pending")
    assert held(order_id) == {"active"} and stripe_http.creates == 1
    with Session(engine) as db:
        for model in (CaptureDecision, Refund):
            assert (
                db.scalar(
                    select(func.count())
                    .select_from(model)
                    .where(model.order_id == order_id)
                )
                == 0
            )
    staff_login(client, None)
    detail = client.get(f"/api/admin/orders/{order_id}").json()
    assert detail["payment_reviews"] == ["settlement_mismatch"]


@pytest.mark.parametrize(
    "older",
    [
        {"status": "open"},
        {"status": "processing"},
        {"status": "expired"},
        {"status": "expired", "definitive_no_capture": True},
    ],
)
def test_older_observation_does_not_clear_a_settlement_mismatch(
    checkout_data: Data, stripe_http: StripeHTTP, older: dict[str, Any]
) -> None:
    adapter, engine = StripeAdapter("sk_test_fixture"), database_engine()
    order_id = place(checkout_data)
    payment_tick(engine, adapter)
    [session] = stripe_http.sessions.values()
    in_flight = replace(adapter.retrieve(session["id"]), **older)
    stripe_http.pay(session)
    session["payment_intent"]["amount_received"] = price - 1
    due_now(order_id)
    payment_tick(engine, adapter)
    assert order_and_payment(order_id)[1].review_reason == "settlement_mismatch"

    with Session(engine) as db, db.begin():
        record_check(db, order_id, "invalid_provider_record")
    with Session(engine) as db, db.begin():
        apply_observation(db, in_flight)
    make_overdue(order_id)
    payment_tick(engine, adapter)
    order, payment = order_and_payment(order_id)
    assert (order.state, payment.review_reason) == ("pending", "settlement_mismatch")
    assert held(order_id) == {"active"}

    session["payment_intent"]["amount_received"] = price
    due_now(order_id)
    payment_tick(engine, adapter)
    order, payment = order_and_payment(order_id)
    assert (order.state, payment.review_reason) == ("kept", None)


def test_temporary_settlement_state_is_flagged_only_when_it_persists(
    checkout_data: Data, stripe_http: StripeHTTP
) -> None:
    adapter, engine = StripeAdapter("sk_test_fixture"), database_engine()
    order_id = place(checkout_data)
    payment_tick(engine, adapter)
    [session] = stripe_http.sessions.values()
    stripe_http.pay(session)
    session["payment_intent"]["status"] = "processing"
    make_overdue(order_id)
    due_now(order_id)
    payment_tick(engine, adapter)
    order, payment = order_and_payment(order_id)
    assert (order.state, payment.review_reason) == ("checking", None)
    age_payment(order_id)
    payment_tick(engine, adapter)
    assert order_and_payment(order_id)[1].review_reason == "payment_unresolved"
    session["payment_intent"]["status"] = "succeeded"
    due_now(order_id)
    payment_tick(engine, adapter)
    order, payment = order_and_payment(order_id)
    assert (order.state, payment.review_reason) == ("kept", None)


def test_migration_round_trip_keeps_payment_and_refund_rows(
    checkout_data: Data,
) -> None:
    refund_for(checkout_data, 100, 200)
    revision = ScriptDirectory.from_config(Config("alembic.ini")).get_revision(
        "f_payment_review"
    )
    assert revision is not None
    rows = {
        "payments": "SELECT order_id, state, expected_minor FROM payments ORDER BY 1",
        "refunds": "SELECT id, status, amount_minor, settlement_key "
        "FROM refunds ORDER BY 1",
    }
    with (
        database_engine().connect() as connection,
        connection.begin() as transaction,
        Operations.context(MigrationContext.configure(connection)),
    ):
        connection.execute(text("UPDATE payments SET review_reason = 'fixture'"))
        connection.execute(
            text("UPDATE refunds SET status = 'blocked', review_reason = 'fixture'")
        )
        before = {name: connection.execute(text(q)).all() for name, q in rows.items()}
        assert before["payments"] and len(before["refunds"]) >= 2
        revision.module.downgrade()
        columns = set(
            connection.scalars(
                text(
                    "SELECT column_name FROM information_schema.columns "
                    "WHERE table_name IN ('payments', 'refunds')"
                )
            )
        )
        assert not columns & {"review_reason", "next_attempt_at"}
        revision.module.upgrade()
        after = {name: connection.execute(text(q)).all() for name, q in rows.items()}
        assert after == before
        assert connection.scalar(
            text(
                "SELECT bool_and(next_attempt_at <= clock_timestamp() "
                "AND review_reason IS NULL) FROM refunds"
            )
        )
        transaction.rollback()


def test_card_and_cash_refunds_due_together_stay_on_their_own_path(
    checkout_data: Data, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("TORI_CASH_ENABLED", "1")
    _, sku, stores = checkout_data
    with (
        TestClient(app, base_url=origin, client=(f"cash-{sku}", 5000)) as member,
        TestClient(app, base_url=origin, client=(f"admin-{sku}", 5000)) as admin,
    ):
        sign_in(member)
        staff_login(admin, None)
        cash_order, amount = pickup_order(member, sku, stores[0])
        cash_desk = f"/api/admin/orders/{cash_order}"
        collected = admin.post(
            f"{cash_desk}/cash/pickup",
            headers=cash_headers("collect"),
            json={"action": "collect", "amount_minor": amount},
        )
        assert collected.status_code == 200, collected.text
        with Session(database_engine()) as db, db.begin():
            order = db.get(Order, cash_order, with_for_update=True)
            assert order is not None
            cash_refund = reserve_refund(
                db,
                order,
                capture_for_refund(db, order),
                uuid4().hex,
                [],
                service_amount=100,
            )
            assert cash_refund is not None
            cash_id = cash_refund.id
        intent, (card_id,) = refund_for(checkout_data, 200)
        with Session(database_engine()) as db:
            card_order = db.get_one(Refund, card_id).order_id

        def pay(order_id: UUID, refund_id: UUID, amount_minor: int) -> int:
            response = admin.post(
                f"/api/admin/orders/{order_id}/cash/refunds/{refund_id}/pay",
                headers=cash_headers(uuid4().hex),
                json={"amount_minor": amount_minor},
            )
            return int(response.status_code)

        assert refund_state(card_id) == ("due", None)
        assert refund_state(cash_id) == ("cash_due", None)
        # The counter cannot pay a card refund, under its own order or the cash one.
        assert pay(card_order, card_id, 200) == 404
        assert pay(cash_order, card_id, 200) == 404
        assert pay(card_order, cash_id, 100) == 404
        assert refund_state(card_id) == ("due", None)

        checked: list[str] = []

        class Provider(RefundProvider):
            def check_charge(self, intent_id: str) -> ChargeSnapshot:
                checked.append(intent_id)
                return super().check_charge(intent_id)

        provider = Provider()
        refund_tick(database_engine(), provider)
        submit_refund(database_engine(), provider, cash_id)
        assert set(checked) == {intent} and len(provider.sent) == 1
        assert refund_state(card_id)[0] == "succeeded"
        assert refund_state(cash_id) == ("cash_due", None)

        assert pay(cash_order, cash_id, 100) == 200
        assert pay(cash_order, cash_id, 100) == 409
        assert refund_state(cash_id) == ("succeeded", None)
        assert len(provider.sent) == 1
        reviews = admin.get(cash_desk).json()["payment_reviews"]
        assert reviews == []


def test_apply_remote_rejects_mismatched_id_or_amount(checkout_data: Data) -> None:
    _, [refund_id] = refund_for(checkout_data, 500)
    with Session(database_engine()) as db:
        refund = db.get_one(Refund, refund_id)
        attempt = RefundAttempt(
            key=f"tori-refund:{refund.id}:1",
            refund_id=refund.id,
            generation=1,
            first_sent_at=database_time(db),
            provider_refund_id="re_expected",
            status="pending",
        )
        for remote in (
            ProviderRefund("re_expected", attempt.key, 499, "succeeded"),
            ProviderRefund("re_other", attempt.key, 500, "succeeded"),
        ):
            with pytest.raises(ValueError, match="Refund identity or amount mismatch"):
                apply_remote(attempt, refund, remote, newest=True)
            assert attempt.provider_refund_id == "re_expected"
            assert attempt.status == "pending"
            assert refund.status == "due"


def test_prepare_submission_blocks_capture_mismatch_and_exceeds_capture(
    checkout_data: Data,
) -> None:
    engine = database_engine()
    bad_snapshots: tuple[Callable[[str], ChargeSnapshot], ...] = (
        lambda intent: ChargeSnapshot(intent, "VND", price, False, (), complete=False),
        lambda intent: ChargeSnapshot(intent, "USD", price, False, ()),
        lambda intent: ChargeSnapshot(intent, "VND", price - 1, False, ()),
        lambda intent: ChargeSnapshot(f"{intent}_other", "VND", price, False, ()),
    )
    for bad in bad_snapshots:
        intent, [refund_id] = refund_for(checkout_data, 100)
        lease = lease_refund(engine, refund_id)
        assert lease is not None
        assert prepare_submission(engine, lease, bad(intent)) is None
        assert refund_state(refund_id) == ("blocked", "capture_mismatch")
        with Session(engine) as db:
            assert (
                db.scalars(
                    select(RefundAttempt.key).where(
                        RefundAttempt.refund_id == refund_id
                    )
                ).all()
                == []
            )

    intent, [refund_id] = refund_for(checkout_data, price)
    first_key = f"tori-refund:{refund_id}:1"
    second_key = f"tori-refund:{refund_id}:2"
    with Session(engine) as db, db.begin():
        now = database_time(db)
        db.add_all(
            [
                RefundAttempt(
                    key=first_key,
                    refund_id=refund_id,
                    generation=1,
                    first_sent_at=now,
                    provider_refund_id="re_first",
                    status="failed",
                ),
                RefundAttempt(
                    key=second_key,
                    refund_id=refund_id,
                    generation=2,
                    first_sent_at=now,
                    provider_refund_id="re_second",
                    status="failed",
                ),
            ]
        )
    lease = lease_refund(engine, refund_id)
    assert lease is not None
    # An older attempt still reading as pending leaves no room for a fresh full send.
    stale_pending = ChargeSnapshot(
        intent,
        "VND",
        price,
        False,
        (
            ProviderRefund("re_first", first_key, price, "pending"),
            ProviderRefund("re_second", second_key, price, "failed"),
        ),
    )
    assert prepare_submission(engine, lease, stale_pending) is None
    assert refund_state(refund_id) == ("blocked", "exceeds_capture")
    with Session(engine) as db:
        assert db.scalars(
            select(RefundAttempt.generation)
            .where(RefundAttempt.refund_id == refund_id)
            .order_by(RefundAttempt.generation)
        ).all() == [1, 2]


def test_decide_capture_rejects_mismatched_amount_currency_or_reused_intent(
    checkout_data: Data,
) -> None:
    engine = database_engine()
    order_a = place(checkout_data)
    checkout_data[0].cookies.clear()
    order_b = place(checkout_data)
    intent_a = f"pi_{uuid4().hex}"
    intent_b = f"pi_{uuid4().hex}"

    for amount_minor, currency in (
        (price - 1, "VND"),
        (0, "VND"),
        (-price, "VND"),
        (price, "USD"),
    ):
        with (
            Session(engine) as db,
            db.begin(),
            pytest.raises(ValueError, match="Capture does not match order"),
        ):
            decide_capture(db, order_a, intent_a, amount_minor, currency)

    with Session(engine) as db:
        order = db.get_one(Order, order_a)
        order.total_minor = 0
        db.flush()
        with pytest.raises(ValueError, match="Capture does not match order"):
            decide_capture(db, order_a, intent_b, 0, "VND")
        db.rollback()

    with Session(engine) as db:
        assert (
            db.scalars(
                select(CaptureDecision).where(CaptureDecision.order_id == order_a)
            ).all()
            == []
        )

    with Session(engine) as db, db.begin():
        assert decide_capture(db, order_a, intent_a, price, "VND") == "sale"

    with (
        Session(engine) as db,
        db.begin(),
        pytest.raises(ValueError, match="Capture belongs to another order"),
    ):
        decide_capture(db, order_b, intent_a, price, "VND")

    with Session(engine) as db:
        saved = db.get_one(CaptureDecision, intent_a)
        assert saved.order_id == order_a
        assert (
            db.scalars(
                select(CaptureDecision).where(CaptureDecision.order_id == order_b)
            ).all()
            == []
        )


def test_a_killed_refund_worker_loses_its_lease_and_may_not_send(
    checkout_data: Data,
) -> None:
    provider, engine = RefundProvider(), database_engine()
    intent, [refund_id] = refund_for(checkout_data, price)
    charge = provider.check_charge(intent)
    killed = lease_refund(engine, refund_id)
    assert killed is not None and lease_refund(engine, refund_id) is None
    with Session(engine) as db, db.begin():
        db.get_one(Payment, killed.order_id).refund_lease_until = database_time(db)
    assert prepare_submission(engine, killed, charge) is None
    second = lease_refund(engine, refund_id)
    assert second is not None
    assert prepare_submission(engine, killed, charge) is None
    assert prepare_submission(engine, second, charge) is not None


def test_a_dispute_blocks_only_the_refunds_of_its_own_payment(
    checkout_data: Data,
) -> None:
    disputed, [stopped] = refund_for(checkout_data, 1)
    _, [free] = refund_for(checkout_data, 1)
    with Session(database_engine()) as db, db.begin():
        observe_charge(db, ChargeSnapshot(disputed, "VND", price, True, ()))
    assert refund_state(stopped) == ("blocked", "dispute_open")
    assert refund_state(free) == ("due", None)


@pytest.mark.parametrize(
    "wrong", [{"complete": False}, {"currency": "USD"}, {"captured_minor": price - 1}]
)
def test_a_charge_that_does_not_match_settles_no_refund(
    checkout_data: Data, wrong: dict[str, Any]
) -> None:
    provider, engine = RefundProvider(), database_engine()
    provider.status = "pending"
    intent, [refund_id] = refund_for(checkout_data, price)
    submit_refund(engine, provider, refund_id)
    [sent] = provider.refunds.values()
    paid = replace(sent, status="succeeded")
    charge = ChargeSnapshot(intent, "VND", price, False, (paid,))
    with (
        pytest.raises(ValueError, match="capture mismatch"),
        Session(engine) as db,
        db.begin(),
    ):
        observe_charge(db, replace(charge, **wrong))
    assert refund_state(refund_id) == ("checking", None)


@pytest.mark.parametrize(
    ("status", "expected"),
    [("succeeded", ("blocked", "unknown_refund")), ("failed", ("due", None))],
)
def test_a_refund_made_outside_tori_blocks_unless_it_failed(
    checkout_data: Data, status: RefundStatus, expected: tuple[str, str | None]
) -> None:
    intent, [refund_id] = refund_for(checkout_data, price)
    foreign = ProviderRefund(f"re_{uuid4().hex}", None, 1, status)
    with Session(database_engine()) as db, db.begin():
        observe_charge(db, ChargeSnapshot(intent, "VND", price, False, (foreign,)))
    assert refund_state(refund_id) == expected


@pytest.mark.parametrize(
    ("meanwhile", "expected"),
    [
        (None, ("blocked", "invalid_provider_record")),
        ("settled", ("succeeded", None)),
        ("replaced", ("checking", None)),
    ],
)
def test_an_unreadable_refund_answer_is_shown_to_staff(
    checkout_data: Data, meanwhile: str | None, expected: tuple[str, str | None]
) -> None:
    provider, engine = RefundProvider(), database_engine()
    _, [refund_id] = refund_for(checkout_data, price)

    def unreadable() -> None:
        with Session(engine) as db, db.begin():
            refund = db.get_one(Refund, refund_id)
            if meanwhile == "settled":
                refund.status = "succeeded"
            elif meanwhile == "replaced":
                db.get_one(Payment, refund.order_id).refund_generation += 1
        raise ValueError("Invalid Stripe refund")

    provider.after_submit = unreadable
    submit_refund(engine, provider, refund_id)
    assert refund_state(refund_id) == expected


def test_an_event_of_a_killed_worker_is_taken_up_again(checkout_data: Data) -> None:
    engine, event_id = database_engine(), f"evt_{uuid4().hex}"
    receive(event_id, "checkout.session.completed", "cs_lost")
    killed = claim_work(engine, inbox=True)
    assert killed is not None and claim_work(engine, inbox=True) is None
    with Session(engine) as db, db.begin():
        event, now = db.get_one(EventInbox, event_id), database_time(db)
        assert event.lease_until is not None and event.lease_until > now
        event.lease_until = now
    second = claim_work(engine, inbox=True)
    assert second is not None and second.event == killed.event
    with Session(engine) as db, db.begin():
        db.get_one(EventInbox, event_id).status = "done"
