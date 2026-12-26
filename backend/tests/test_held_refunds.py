import itertools
import os
from collections.abc import Callable, Iterator
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from datetime import timedelta
from threading import Barrier
from uuid import UUID, uuid4

import pytest
import test_payment_recovery
from fastapi.testclient import TestClient
from httpx2 import Response
from sqlalchemy import select
from sqlalchemy.orm import Session
from test_cash import cash_headers
from test_checkout import headers, origin, staff_login
from test_payment_recovery import (
    Data,
    RefundProvider,
    pass_time,
    price,
    refund_for,
    refund_state,
)

from tori.db import database_engine
from tori.held_refunds import refund_provider
from tori.main import app
from tori.models import OrderHistory, Refund
from tori.refunds import ProviderRefund, observe_charge, refund_tick, submit_refund

pytestmark = pytest.mark.skipif(
    "TORI_TEST_DATABASE_URL" not in os.environ,
    reason="Set TORI_TEST_DATABASE_URL to a migrated disposable PostgreSQL database",
)
checkout_data = test_payment_recovery.checkout_data
full_cap = test_payment_recovery.full_cap
stripe_fake = test_payment_recovery.stripe_fake
stock_for_refunds = test_payment_recovery.stock_for_refunds
page = "/api/admin/refunds"


@pytest.fixture
def provider() -> Iterator[RefundProvider]:
    fake = RefundProvider()
    app.dependency_overrides[refund_provider] = lambda: fake
    yield fake
    app.dependency_overrides.pop(refund_provider)


def refused(data: Data, provider: RefundProvider) -> tuple[str, UUID]:
    """A refund that Stripe refused until Tori stopped sending it."""
    provider.status = "failed"
    intent, [refund_id] = refund_for(data, price)
    for _ in range(3):
        submit_refund(database_engine(), provider, refund_id)
        pass_time(refund_id, timedelta(hours=1))
    assert refund_state(refund_id) == ("needs_review", "refund_refused")
    provider.sent.clear()
    return intent, refund_id


def row(client: TestClient, refund_id: UUID) -> dict[str, object] | None:
    # Other tests leave more held refunds than one page of the list holds.
    for offset in itertools.count(0, 50):
        response = client.get(page, params={"offset": offset})
        assert response.status_code == 200, response.text
        assert response.headers["cache-control"] == "no-store"
        rows: list[dict[str, object]] = response.json()
        for one in rows:
            if one["id"] == str(refund_id):
                return one
        if len(rows) < 50:
            return None
    raise AssertionError


def retry(client: TestClient, refund_id: UUID, key: str | None = None) -> Response:
    return client.post(
        f"{page}/{refund_id}/retry", headers=cash_headers(key or uuid4().hex)
    )


def by_hand(
    client: TestClient,
    refund_id: UUID,
    *,
    key: str | None = None,
    amount: int = price,
    reason: str = "Bank transfer, ref 42",
) -> Response:
    return client.post(
        f"{page}/{refund_id}/paid-by-hand",
        headers=cash_headers(key or uuid4().hex),
        json={"amount_minor": amount, "reason": reason},
    )


def code(response: Response) -> tuple[int, str]:
    return response.status_code, response.json()["detail"]["code"]


def test_only_administrators_see_and_settle_held_refunds(
    checkout_data: Data, provider: RefundProvider
) -> None:
    client, _, stores = checkout_data
    _, refund_id = refused(checkout_data, provider)
    _, [waiting] = refund_for(checkout_data, price)
    client.cookies.clear()
    for user in (None, stores[0]):
        if user is not None:
            staff_login(client, user)
        assert client.get(page).status_code in (401, 403)
        assert retry(client, refund_id).status_code == 403
        assert by_hand(client, refund_id).status_code == 403
    assert refund_state(refund_id) == ("needs_review", "refund_refused")

    staff_login(client, None)
    with Session(database_engine()) as db:
        order_id = db.get_one(Refund, refund_id).order_id
    assert row(client, refund_id) == {
        "id": str(refund_id),
        "order_id": str(order_id),
        "amount_minor": price,
        "currency": "VND",
        "reason": "refund_refused",
        "can_settle": True,
    }
    assert row(client, waiting) is None
    for action in ("retry", "paid-by-hand"):
        path = f"{page}/{refund_id}/{action}"
        body = {"amount_minor": price, "reason": "x"}
        other_site = {"Origin": "https://evil.test", "Idempotency-Key": "k"}
        assert client.post(path, headers=other_site, json=body).status_code == 403
        assert client.post(path, headers=headers, json=body).status_code == 422
    assert code(retry(client, uuid4())) == (404, "refund_not_found")
    assert code(by_hand(client, uuid4())) == (404, "refund_not_found")
    assert client.get(f"{page}?offset=100000").json() == []


@pytest.mark.parametrize("reason", ["provider_refund_missing", None])
def test_nobody_pays_a_refund_that_stripe_may_have_paid(
    checkout_data: Data, provider: RefundProvider, reason: str | None
) -> None:
    client = checkout_data[0]
    _, refund_id = refused(checkout_data, provider)
    with Session(database_engine()) as db, db.begin():
        db.get_one(Refund, refund_id).review_reason = reason
    staff_login(client, None)
    shown = row(client, refund_id)
    assert shown is not None and shown["can_settle"] is False
    assert code(by_hand(client, refund_id)) == (409, "refund_not_held")
    assert code(retry(client, refund_id)) == (409, "refund_not_held")
    assert refund_state(refund_id) == ("needs_review", reason)
    assert provider.sent == []


def test_a_refund_paid_by_hand_is_closed_once_and_logged(
    checkout_data: Data, provider: RefundProvider
) -> None:
    client = checkout_data[0]
    intent, refund_id = refused(checkout_data, provider)
    admin = staff_login(client, None)
    assert code(by_hand(client, refund_id, amount=price - 1)) == (
        409,
        "refund_amount_mismatch",
    )
    for unreadable in ("  ", "Bank\x00transfer"):
        assert by_hand(client, refund_id, reason=unreadable).status_code == 422
    assert refund_state(refund_id) == ("needs_review", "refund_refused")

    done = by_hand(client, refund_id, key="once")
    assert done.status_code == 200, done.text
    assert refund_state(refund_id) == ("succeeded", None)
    # The same click sent again hears the same answer; any other one may not pay.
    assert by_hand(client, refund_id, key="once").json() == done.json()
    assert code(by_hand(client, refund_id)) == (409, "refund_not_held")
    assert code(retry(client, refund_id)) == (409, "refund_not_held")
    assert row(client, refund_id) is None

    for _ in range(2):
        with Session(database_engine()) as db, db.begin():
            observe_charge(db, provider.check_charge(intent))
        pass_time(refund_id, timedelta(days=1))
        refund_tick(database_engine(), provider)
    assert refund_state(refund_id) == ("succeeded", None)
    assert provider.sent == []

    entries = client.get("/api/admin/audit?action=refund.paid_by_hand").json()
    [entry] = [e for e in entries["entries"] if e["subject_id"] == str(refund_id)]
    with Session(database_engine()) as db:
        order_id = db.get_one(Refund, refund_id).order_id
        [history] = db.scalars(
            select(OrderHistory).where(
                OrderHistory.order_id == order_id, OrderHistory.actor_id == admin
            )
        )
        # Account deletion, also of the older release, removes the reason of "cash:".
        assert history.operation == f"cash:by_hand:{refund_id}"
    assert entry["actor_id"] == str(admin)
    assert entry["order_id"] == str(order_id)
    assert entry["refund"] == {
        "amount_minor": price,
        "currency": "VND",
        "reason": "Bank transfer, ref 42",
    }
    # The older release reads only whole numbers here.
    assert entry["details"] is None


def test_a_retry_sends_once_and_a_new_refusal_holds_the_refund_again(
    checkout_data: Data, provider: RefundProvider
) -> None:
    client, engine = checkout_data[0], database_engine()
    intent, refund_id = refused(checkout_data, provider)
    staff_login(client, None)

    assert retry(client, refund_id, "again").status_code == 204
    # Both the same click and a late event of the old refusal leave the retry alone.
    assert retry(client, refund_id, "again").status_code == 204
    assert code(retry(client, refund_id)) == (409, "refund_not_held")
    with Session(engine) as db, db.begin():
        observe_charge(db, provider.check_charge(intent))
    assert code(by_hand(client, refund_id)) == (409, "refund_not_held")
    refund_tick(engine, provider)
    assert len(provider.sent) == 1
    assert refund_state(refund_id) == ("needs_review", "refund_refused")
    # A replayed click is no new retry.
    assert retry(client, refund_id, "again").status_code == 204
    for _ in range(3):
        pass_time(refund_id, timedelta(days=1))
        refund_tick(engine, provider)
    assert len(provider.sent) == 1

    provider.status = "succeeded"
    assert retry(client, refund_id).status_code == 204
    refund_tick(engine, provider)
    assert refund_state(refund_id) == ("succeeded", None)
    assert len(provider.sent) == len(set(provider.sent)) == 2
    assert code(by_hand(client, refund_id)) == (409, "refund_not_held")
    entries = client.get("/api/admin/audit?action=refund.retry").json()["entries"]
    logged = [e["refund"] for e in entries if e["subject_id"] == str(refund_id)]
    assert logged == [{"amount_minor": price, "currency": "VND", "reason": None}] * 2


def test_a_refund_that_bounced_can_be_retried(
    checkout_data: Data, provider: RefundProvider
) -> None:
    client, engine = checkout_data[0], database_engine()
    intent, [refund_id] = refund_for(checkout_data, price)
    refund_tick(engine, provider)
    [(key, remote)] = provider.refunds.items()
    provider.refunds[key] = replace(remote, status="failed")
    with Session(engine) as db, db.begin():
        observe_charge(db, provider.check_charge(intent))
    assert refund_state(refund_id) == ("needs_review", "refund_bounced")
    staff_login(client, None)
    assert retry(client, refund_id).status_code == 204
    refund_tick(engine, provider)
    assert refund_state(refund_id) == ("succeeded", None)
    assert len(provider.sent) == 2


def test_a_refused_retry_of_a_bounced_refund_is_held_at_once(
    checkout_data: Data, provider: RefundProvider
) -> None:
    client, engine = checkout_data[0], database_engine()
    intent, [refund_id] = refund_for(checkout_data, price)
    refund_tick(engine, provider)
    [(key, remote)] = provider.refunds.items()
    provider.refunds[key] = replace(remote, status="failed")
    with Session(engine) as db, db.begin():
        observe_charge(db, provider.check_charge(intent))
    staff_login(client, None)

    provider.status = "failed"
    for sends in (2, 3):
        assert retry(client, refund_id).status_code == 204
        for _ in range(3):
            refund_tick(engine, provider)
            assert refund_state(refund_id) == ("needs_review", "refund_refused")
            pass_time(refund_id, timedelta(days=1))
        assert len(provider.sent) == sends
    held = row(client, refund_id)
    assert held is not None and held["can_settle"] is True


def test_two_held_refunds_of_one_charge_are_both_retried(
    checkout_data: Data, provider: RefundProvider
) -> None:
    client, engine = checkout_data[0], database_engine()
    provider.status = "failed"
    _, refund_ids = refund_for(checkout_data, price - 100, 100)
    for _ in range(4):
        for refund_id in refund_ids:
            submit_refund(engine, provider, refund_id)
            pass_time(refund_id, timedelta(hours=1))
    provider.sent.clear()
    provider.status = "succeeded"
    staff_login(client, None)
    for refund_id in refund_ids:
        assert retry(client, refund_id).status_code == 204
    refund_tick(engine, provider)
    assert [refund_state(one)[0] for one in refund_ids] == ["succeeded"] * 2
    assert len(provider.sent) == 2


def test_a_key_belongs_to_one_refund_and_one_administrator(
    checkout_data: Data, provider: RefundProvider
) -> None:
    client, engine = checkout_data[0], database_engine()
    provider.status = "failed"
    _, [first, second] = refund_for(checkout_data, 100, 100)
    for _ in range(4):
        for refund_id in (first, second):
            submit_refund(engine, provider, refund_id)
            pass_time(refund_id, timedelta(hours=1))
    other = TestClient(app, base_url=origin)
    for one in (client, other):
        staff_login(one, None)

    done = by_hand(client, first, key="mine", amount=100)
    assert done.status_code == 200, done.text
    taken = (409, "idempotency_conflict")
    assert code(by_hand(client, second, key="mine", amount=100)) == taken
    assert code(retry(client, second, "mine")) == taken
    assert code(by_hand(other, first, key="mine", amount=100)) == taken
    assert by_hand(client, first, key="mine", amount=100).json() == done.json()
    assert refund_state(second) == ("needs_review", "refund_refused")

    assert retry(client, second, "again").status_code == 204
    assert code(retry(other, second, "again")) == taken
    assert code(retry(client, first, "again")) == taken


@pytest.mark.parametrize("second", ["by_hand", "retry"])
def test_two_administrators_at_once_give_one_way_to_pay(
    checkout_data: Data, provider: RefundProvider, second: str
) -> None:
    client = checkout_data[0]
    _, refund_id = refused(checkout_data, provider)
    provider.status = "succeeded"
    # Both have read the refund as held before either of them closes it.
    both, check = Barrier(2), provider.check_charge

    def slow(intent_id: str):  # type: ignore[no-untyped-def]
        if second == "by_hand":
            both.wait(timeout=10)
        return check(intent_id)

    provider.check_charge = slow  # type: ignore[method-assign]
    other = TestClient(app, base_url=origin)
    for one in (client, other):
        staff_login(one, None)
    actions: list[Callable[[], Response]] = [
        lambda: by_hand(client, refund_id),
        lambda: (
            by_hand(other, refund_id)
            if second == "by_hand"
            else retry(other, refund_id)
        ),
    ]
    with ThreadPoolExecutor(max_workers=2) as pool:
        answers = [run.result(20) for run in [pool.submit(act) for act in actions]]
    [lost] = [answer for answer in answers if answer.status_code >= 300]
    assert code(lost) == (409, "refund_not_held")
    provider.check_charge = check  # type: ignore[method-assign]
    refund_tick(database_engine(), provider)
    paid = 200 in [answer.status_code for answer in answers]
    assert refund_state(refund_id) == ("succeeded", None)
    assert len(provider.sent) == (0 if paid else 1)


def test_nobody_pays_by_hand_while_the_provider_is_still_answering(
    checkout_data: Data, provider: RefundProvider
) -> None:
    client, engine = checkout_data[0], database_engine()
    _, refund_id = refused(checkout_data, provider)
    provider.status = "succeeded"
    staff_login(client, None)
    assert retry(client, refund_id).status_code == 204
    during: list[tuple[int, str]] = []

    def answer_lost() -> None:
        during.append(code(by_hand(client, refund_id)))
        raise OSError

    provider.after_submit = answer_lost
    submit_refund(engine, provider, refund_id)
    during.append(code(by_hand(client, refund_id)))
    assert during == [(409, "refund_not_held")] * 2
    provider.after_submit = lambda: None
    pass_time(refund_id, timedelta(minutes=1))
    refund_tick(engine, provider)
    assert refund_state(refund_id) == ("succeeded", None)
    assert len(provider.sent) == 1


def test_a_worker_that_checked_before_the_repayment_sends_nothing(
    checkout_data: Data, provider: RefundProvider
) -> None:
    client = checkout_data[0]
    _, refund_id = refused(checkout_data, provider)
    staff_login(client, None)
    check, answers = provider.check_charge, list[int]()

    def pay_meanwhile(intent_id: str):  # type: ignore[no-untyped-def]
        provider.check_charge = check  # type: ignore[method-assign]
        answers.append(by_hand(client, refund_id).status_code)
        return check(intent_id)

    provider.check_charge = pay_meanwhile  # type: ignore[method-assign]
    submit_refund(database_engine(), provider, refund_id)
    assert answers == [200]
    assert provider.sent == []
    assert refund_state(refund_id) == ("succeeded", None)


@pytest.mark.parametrize("wrong", ["other_capture", "more_refunds"])
def test_a_mismatch_seen_late_does_not_reopen_a_refund_paid_by_hand(
    checkout_data: Data, provider: RefundProvider, wrong: str
) -> None:
    client = checkout_data[0]
    _, refund_id = refused(checkout_data, provider)
    staff_login(client, None)
    check, answers = provider.check_charge, list[int]()

    def pay_meanwhile(intent_id: str):  # type: ignore[no-untyped-def]
        provider.check_charge = check  # type: ignore[method-assign]
        answers.append(by_hand(client, refund_id).status_code)
        if wrong == "other_capture":
            return replace(check(intent_id), captured_minor=price - 1)
        with Session(database_engine()) as db, db.begin():
            paid = db.get_one(Refund, refund_id)
            db.add(
                Refund(
                    order_id=paid.order_id,
                    intent_id=paid.intent_id,
                    operation=uuid4().hex,
                    amount_minor=1,
                )
            )
        return check(intent_id)

    provider.check_charge = pay_meanwhile  # type: ignore[method-assign]
    submit_refund(database_engine(), provider, refund_id)
    assert answers == [200]
    assert refund_state(refund_id) == ("succeeded", None)
    pass_time(refund_id, timedelta(days=1))
    refund_tick(database_engine(), provider)
    assert provider.sent == []
    assert refund_state(refund_id) == ("succeeded", None)


@pytest.mark.parametrize("news", ["dispute", "dashboard", "unreachable"])
def test_the_provider_is_asked_before_a_repayment_by_hand(
    checkout_data: Data, provider: RefundProvider, news: str
) -> None:
    """Its event can be late: a dispute or a refund in the dashboard also pays."""
    client = checkout_data[0]
    intent, refund_id = refused(checkout_data, provider)
    staff_login(client, None)
    expected, state = (409, "refund_not_held"), ("blocked", "unknown_refund")
    if news == "dispute":
        provider.disputed.add(intent)
        state = ("blocked", "dispute_open")
    elif news == "dashboard":
        provider.refunds["other"] = ProviderRefund("re_x", None, price, "succeeded")
    else:

        def down(intent_id: str) -> None:
            raise LookupError

        provider.check_charge = down  # type: ignore[assignment,method-assign]
        expected = (503, "refund_check_failed")
        state = ("needs_review", "refund_refused")
    assert code(by_hand(client, refund_id)) == expected
    assert refund_state(refund_id) == state
    held = row(client, refund_id)
    assert held is not None
    assert (held["reason"], held["can_settle"]) == (state[1], news == "unreachable")


def test_a_dispute_ends_a_retry_that_was_not_sent(
    checkout_data: Data, provider: RefundProvider
) -> None:
    client, engine = checkout_data[0], database_engine()
    intent, refund_id = refused(checkout_data, provider)
    staff_login(client, None)
    assert retry(client, refund_id).status_code == 204
    provider.disputed.add(intent)
    refund_tick(engine, provider)
    assert refund_state(refund_id) == ("blocked", "dispute_open")
    provider.disputed.clear()
    pass_time(refund_id, timedelta(days=1))
    refund_tick(engine, provider)
    assert refund_state(refund_id) == ("needs_review", "refund_refused")
    assert provider.sent == []
