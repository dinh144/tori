import csv
import hashlib
import hmac
import json
import os
import secrets
import time
from collections.abc import Callable, Iterator
from concurrent.futures import Future, ThreadPoolExecutor
from dataclasses import replace
from datetime import UTC, datetime, timedelta, tzinfo
from decimal import Decimal
from itertools import count
from pathlib import Path
from threading import Barrier, Event
from typing import Any
from urllib.parse import parse_qs, urlsplit
from uuid import UUID, uuid4

import pytest
from alembic.config import Config
from alembic.migration import MigrationContext
from alembic.operations import Operations
from alembic.script import ScriptDirectory
from fastapi import HTTPException
from fastapi.testclient import TestClient
from httpx2 import Client
from httpx2 import Response as HTTPResponse
from sqlalchemy import ColumnElement, delete, func, select, text, update
from sqlalchemy import event as sqlalchemy_event
from sqlalchemy.exc import DBAPIError, IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session

from tori.account_mail import (
    FakeMailtrap,
    MailMessage,
    deliver_mail,
    deliver_push,
    mails_per_recipient,
    visit_reminder_message,
    workshop_reminder_mail_kind,
)
from tori.assistant_tools import Search, search
from tori.auth import passwords, session_cookie, token_hash
from tori.checkout import guest_cookie
from tori.db import database_engine
from tori.demo import catalogue_path, weights_path
from tori.discounts import (
    DiscountTerms,
    allocate_discount,
    check_charge,
    discount_total,
)
from tori.fit_withdrawal import affected_orders, legacy_reason
from tori.main import app
from tori.models import (
    AdminAuditEvent,
    Appointment,
    Bike,
    Booking,
    BookingUnit,
    CaptureDecision,
    Cart,
    Checkout,
    DeliveryCoverage,
    DeliveryLocality,
    DeskRoleChange,
    DeskStockMovement,
    DiscountCode,
    DiscountPolicy,
    EventInbox,
    ExchangeRate,
    FitNotice,
    GuestSession,
    HandoverEvent,
    HardwareFitEvidence,
    Hold,
    HoldLine,
    Inventory,
    LoginLimit,
    MailProof,
    Order,
    OrderAccessGrant,
    OrderClaim,
    OrderLine,
    OrderUnit,
    OutboxJob,
    PartHotspot,
    Payment,
    PickupSlot,
    Product,
    ProductFinish,
    ProductMedia,
    ProductPhoto,
    ProductTranslation,
    Quote,
    Refund,
    RefundAttempt,
    RepairQuote,
    ReturnPhoto,
    ReviewChange,
    Shipment,
    ShippingWeightBand,
    StockMovement,
    Store,
    User,
    Variant,
    WorkshopDay,
)
from tori.models import Session as LoginSession
from tori.order_access import grant_cookie, lock_photo_limit
from tori.orders import close_without_capture, decide_capture, expire_due
from tori.payments import (
    ProviderEvent,
    SessionObservation,
    payment_adapter,
    payment_tick,
    run_one,
)
from tori.rates import (
    RateObservation,
    database_time,
    local_time,
    refresh_rate,
    return_cutoff,
)
from tori.real_catalogue import Item, seed_real_catalogue, sourced_weight_grams
from tori.refunds import ChargeSnapshot, ProviderRefund, submit_refund
from tori.stripe_adapter import StripeAdapter

pytestmark = pytest.mark.skipif(
    "TORI_TEST_DATABASE_URL" not in os.environ,
    reason="Set TORI_TEST_DATABASE_URL to a migrated disposable PostgreSQL database",
)
origin = "https://tori.test"
headers = {"Origin": origin}


def audit_mark() -> int:
    with Session(database_engine()) as db:
        return db.scalar(select(func.max(AdminAuditEvent.id))) or 0


def audit_actions(after: int) -> set[str]:
    with Session(database_engine()) as db:
        query = select(AdminAuditEvent.action).where(AdminAuditEvent.id > after)
        return set(db.scalars(query))


def park_earlier_work(db: Session) -> None:
    """Work of earlier tests is due later: a sweep or a worker takes only this test's."""
    later = database_time(db) + timedelta(days=1)
    db.execute(update(Order).where(Order.state != "closed").values(deadline=later))
    db.execute(update(Refund).values(next_attempt_at=later))
    db.execute(update(OutboxJob).values(next_run_at=later))
    db.execute(update(EventInbox).values(next_run_at=later))
    db.execute(update(Payment).values(last_checked_at=later))


@pytest.fixture
def checkout_data(
    monkeypatch: pytest.MonkeyPatch, request: pytest.FixtureRequest
) -> Iterator[tuple[TestClient, str, list[int]]]:
    monkeypatch.setenv("DATABASE_URL", os.environ["TORI_TEST_DATABASE_URL"])
    monkeypatch.setenv("APP_ORIGIN", origin)
    monkeypatch.setenv("STRIPE_SECRET_KEY", "sk_test_fixture")
    monkeypatch.delenv("STRIPE_LOG", raising=False)
    # A letter first: digits at the start can read as a telephone number in the chat.
    sku = f"b{uuid4().hex[1:]}"
    with Session(database_engine()) as db:
        park_earlier_work(db)
        kind = getattr(request, "param", "bike")
        bike_id = None
        if kind == "bike":
            bike = Bike(slug=sku, category="city", published=True)
            db.add(bike)
            db.flush()
            bike_id = bike.id
        product = Product(
            slug=sku, bike_id=bike_id, category="city", kind=kind, lifecycle="active"
        )
        db.add(product)
        db.flush()
        if bike_id is not None:
            db.add(ProductFinish(product_id=product.id, name="black"))
            db.flush()
        variant = Variant(
            product_id=product.id,
            options={"size": "M", "finish": "black"} if bike_id is not None else {},
            sku=sku,
            bike_id=bike_id,
            size="M" if bike_id is not None else None,
            finish="black" if bike_id is not None else None,
            price_vnd=6_500_125,
            weight_grams=5000,
        )
        db.add(variant)
        db.flush()
        stores = list(db.scalars(select(Store.id).order_by(Store.id)))
        assert len(stores) == 2
        db.add_all(
            Inventory(store_id=store, variant_id=variant.id, on_hand=1)
            for store in stores
        )
        # Most tests mail buyer@example.test or rider@example.test: earlier tests must
        # not use up their caps.
        for kind in ("order_mail", "test_ride"):
            db.execute(delete(LoginLimit).where(LoginLimit.client.like(f"{kind}:%")))
        db.commit()
    with TestClient(app, base_url=origin, client=(sku, 5000)) as client:
        yield client, sku, stores


def test_cart_refuses_unpriced_stock(
    checkout_data: tuple[TestClient, str, list[int]],
) -> None:
    client, sku, _ = checkout_data
    with Session(database_engine()) as db, db.begin():
        variant = db.scalars(select(Variant).where(Variant.sku == sku)).one()
        variant.price_vnd = None
    cart = client.get("/api/cart").json()
    response = client.put(
        f"/api/cart/lines/{sku}",
        headers=headers,
        json={
            "checkout_id": cart["checkout_id"],
            "revision": cart["revision"],
            "quantity": 1,
        },
    )
    assert response.status_code == 409
    assert response.json()["detail"]["code"] == "price_unverified"
    assert client.get("/api/cart").json()["lines"] == []


def test_guest_cart_revision_stock_csrf_and_isolation(
    checkout_data: tuple[TestClient, str, list[int]],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client, sku, stores = checkout_data
    response = client.get("/api/cart")
    cart = response.json()
    assert response.headers["cache-control"] == "no-store"
    assert "set-cookie" not in response.headers
    path = f"/api/cart/lines/{sku}"
    data = {
        "checkout_id": cart["checkout_id"],
        "revision": cart["revision"],
        "quantity": 2,
    }
    refused = client.put(path, json=data)
    assert refused.status_code == 403
    assert refused.headers["cache-control"] == "no-store"
    assert (
        client.put(path, headers=headers, json={**data, "quantity": 3}).json()[
            "detail"
        ]["code"]
        == "stock_unavailable"
    )
    assert (
        client.put(path, headers=headers, json={**data, "quantity": 11}).status_code
        == 422
    )
    monkeypatch.setattr("tori.checkout.max_cart_lines", 0)
    full = client.put(path, headers=headers, json=data)
    assert full.status_code == 409 and full.json()["detail"]["code"] == "cart_full"
    monkeypatch.setattr("tori.checkout.max_cart_lines", 1)
    updated = client.put(path, headers=headers, json=data).json()
    assert updated["lines"][0]["size"] == "M"
    assert [
        (stock["store_id"], stock["available"])
        for stock in updated["lines"][0]["stock"]
    ] == [(store, 1) for store in stores]
    assert updated["revision"] == cart["revision"] + 1
    assert (
        client.put(path, headers=headers, json=data).json()["detail"]["code"]
        == "cart_changed"
    )
    with TestClient(app, base_url=origin) as other:
        assert other.get("/api/cart").json()["lines"] == []
        assert (
            other.post(
                "/api/quotes",
                headers=headers,
                json={
                    "checkout_id": updated["checkout_id"],
                    "revision": updated["revision"],
                    "locale": "vi",
                    "pickup_store_id": stores[0],
                },
            ).status_code
            == 404
        )

    assert (
        client.delete(
            path,
            headers=headers,
            params={
                "checkout_id": updated["checkout_id"],
                "revision": updated["revision"],
            },
        ).json()["lines"]
        == []
    )


def test_saved_setup_replays_and_rechecks_without_checkout_writes(
    checkout_data: tuple[TestClient, str, list[int]],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client, sku, stores = checkout_data
    email = f"{sku}@example.test"
    other_email = f"other-{sku}@example.test"
    attachment_sku = f"part-{sku}"
    with Session(database_engine()) as db:
        quotes_before = db.scalar(select(func.count()).select_from(Quote))
        db.add_all(
            User(email=address, password_hash=passwords.hash("local-test"))
            for address in (email, other_email)
        )
        product = Product(
            slug=attachment_sku, category="city", kind="accessory", lifecycle="active"
        )
        db.add(product)
        db.flush()
        attachment = Variant(
            product_id=product.id, sku=attachment_sku, options={}, price_vnd=340_000
        )
        db.add(attachment)
        db.flush()
        db.add(Inventory(store_id=stores[0], variant_id=attachment.id, on_hand=1))
        attachment_id = attachment.id
        db.commit()
    item = {"sku": sku, "mode": "bike", "variant_revision": 1, "product_revision": 1}
    addon = {
        "sku": attachment_sku,
        "mode": "installed",
        "position": "handlebar",
        "interface": "handlebar_clamp",
        "variant_revision": 1,
        "product_revision": 1,
    }
    body = {"items": [item, addon]}
    key = {**headers, "Idempotency-Key": str(uuid4())}
    assert client.post("/api/setups", json=body, headers=key).status_code == 401
    assert (
        client.post(
            "/api/auth/login",
            json={"email": email, "password": "local-test"},
            headers=headers,
        ).status_code
        == 200
    )
    assert (
        client.post(
            "/api/setups",
            json=body,
            headers={"Idempotency-Key": key["Idempotency-Key"]},
        ).status_code
        == 403
    )
    response = client.post("/api/setups", json=body, headers=key)
    assert response.status_code == 201, response.text
    saved = response.json()
    assert saved["items"][0]["options"] == {"size": "M", "finish": "black"}
    assert saved["items"][1]["position"] == "handlebar"
    assert saved["items"][1]["fit_at_save"]["reason"] == "exact_stock_lots_required"
    with monkeypatch.context() as small:
        small.setattr("tori.setups.max_setups", 1)
        more = {**headers, "Idempotency-Key": str(uuid4())}
        full = client.post("/api/setups", json=body, headers=more)
        assert full.status_code == 409
        assert full.json()["detail"]["code"] == "setup_limit"
        assert client.post("/api/setups", json=body, headers=key).json() == saved
    path = f"/api/setups/{saved['id']}?pickup_store_id={stores[0]}"
    response = client.get(path)
    assert response.headers["cache-control"] == "no-store"
    assert response.json()["estimate_blockers"] == ["installation_not_quoted"]
    with TestClient(app, base_url=origin, client=(sku, 5000)) as other:
        assert other.get(path).status_code == 401
        assert (
            other.post(
                "/api/auth/login",
                json={"email": other_email, "password": "local-test"},
                headers=headers,
            ).status_code
            == 200
        )
        assert other.get(path).status_code == 404
    loose = {
        "items": [item, {**addon, "mode": "loose", "position": None, "interface": None}]
    }
    assert client.post("/api/setups", json=loose, headers=key).status_code == 409
    response = client.post(
        "/api/setups", json=loose, headers={**headers, "Idempotency-Key": str(uuid4())}
    )
    assert response.status_code == 201, response.text
    loose_path = f"/api/setups/{response.json()['id']}?pickup_store_id={stores[0]}"
    estimate = client.get(loose_path).json()["pickup_estimate"]
    assert estimate["total_minor"] == 6_840_125
    assert estimate["pickup_date_confirmed"] is False
    with Session(database_engine()) as db:
        stock = db.get(Inventory, (stores[0], attachment_id, "unverified"))
        assert stock is not None
        stock.held = 1
        db.commit()
        assert client.get(loose_path).json()["current"][1]["availability"] == "unknown"
        db.add(Inventory(store_id=stores[1], variant_id=attachment_id, on_hand=0))
        db.commit()
        assert client.get(loose_path).json()["current"][1]["availability"] == "sold_out"
        row = db.get(Variant, attachment_id)
        assert row is not None
        row.archived = True
        row.revision += 1
        db.commit()
        assert db.scalar(select(func.count()).select_from(Quote)) == quotes_before
    reopened = client.get(path).json()
    assert reopened["items"] == saved["items"]
    assert reopened["current"][1]["availability"] == "withdrawn"
    assert reopened["current"][1]["pair_fit"]["result"] == "unknown"
    assert reopened["pickup_estimate"] is None
    assert client.post("/api/setups", json=body, headers=key).json() == saved


def test_member_adopts_browsers_guest_checkout(
    checkout_data: tuple[TestClient, str, list[int]],
) -> None:
    client, sku, _ = checkout_data
    engine = database_engine()
    email = f"{sku}@example.test"
    with Session(engine) as db:
        db.add(User(email=email, password_hash=passwords.hash("local-test")))
        db.commit()
    assert (
        client.post(
            "/api/auth/login",
            headers=headers,
            json={"email": email, "password": "local-test"},
        ).status_code
        == 200
    )
    token = client.cookies.get(session_cookie)
    assert token is not None
    both_tabs = Barrier(2)

    def checkout_in_tab() -> str:
        with TestClient(app, base_url=origin) as tab:
            both_tabs.wait(timeout=5)
            response = tab.put(
                f"/api/cart/lines/{sku}",
                headers={**headers, "Cookie": f"{session_cookie}={token}"},
                json={"checkout_id": str(UUID(int=0)), "revision": 1, "quantity": 1},
            )
            assert response.status_code in (200, 409)
            return str(response.json().get("checkout_id"))

    with ThreadPoolExecutor(max_workers=2) as tabs:
        first = tabs.submit(checkout_in_tab)
        second = tabs.submit(checkout_in_tab)
        written = {first.result(), second.result()} - {"None"}
    original = client.get("/api/cart").json()
    assert written == {original["checkout_id"]}
    assert client.post("/api/logout", headers=headers).status_code == 204
    guest = client.get("/api/cart").json()
    assert guest["checkout_id"] != original["checkout_id"]
    written = client.put(
        f"/api/cart/lines/{sku}",
        headers=headers,
        json={
            "checkout_id": guest["checkout_id"],
            "revision": guest["revision"],
            "quantity": 1,
        },
    ).json()
    assert (
        client.post(
            "/api/auth/login",
            headers=headers,
            json={"email": email, "password": "local-test"},
        ).status_code
        == 200
    )
    member = client.get("/api/cart").json()
    assert member["checkout_id"] == written["checkout_id"]
    assert member["lines"][0]["sku"] == sku
    assert client.get("/api/cart").json()["checkout_id"] == member["checkout_id"]
    assert client.post("/api/logout", headers=headers).status_code == 204
    assert client.get("/api/cart").json()["lines"] == []


def test_cart_mutations_reject_equal_revision_from_another_account(
    checkout_data: tuple[TestClient, str, list[int]],
) -> None:
    _, sku, stores = checkout_data
    password = "local-test"
    emails = [f"{account}-{sku}@example.test" for account in ("first", "second")]
    with Session(database_engine()) as db, db.begin():
        db.add_all(
            User(email=email, password_hash=passwords.hash(password))
            for email in emails
        )
    day = datetime.now(local_time).date() + timedelta(days=1)
    starts = datetime.combine(day, datetime.min.time(), local_time) + timedelta(hours=9)
    service: dict[str, str | int] = {
        "service": "quick-check",
        "store_id": stores[0],
        "starts_at": starts.isoformat(),
    }
    line_path = f"/api/cart/lines/{sku}"
    services_path = "/api/cart/services"
    with TestClient(app, base_url=origin, client=(sku, 5000)) as client:
        carts = []
        for email, quantity in zip(emails, (2, 1), strict=True):
            login = client.post(
                "/api/auth/login",
                headers=headers,
                json={"email": email, "password": password},
            )
            assert login.status_code == 200, login.text
            cart = client.get("/api/cart").json()
            line = client.put(
                line_path,
                headers=headers,
                json={
                    "checkout_id": cart["checkout_id"],
                    "revision": cart["revision"],
                    "quantity": quantity,
                },
            )
            assert line.status_code == 200, line.text
            cart = line.json()
            edited = client.post(
                services_path,
                headers=headers,
                json={
                    "checkout_id": cart["checkout_id"],
                    "revision": cart["revision"],
                    **service,
                },
            )
            assert edited.status_code == 201, edited.text
            carts.append(client.get("/api/cart").json())
            if quantity == 2:
                assert client.post("/api/logout", headers=headers).status_code == 204

        stale, current = carts
        assert stale["checkout_id"] != current["checkout_id"]
        assert stale["revision"] == current["revision"]
        service_path = f"{services_path}/{current['services'][0]['id']}"
        mutations: list[tuple[str, str, str, dict[str, str | int]]] = [
            ("PUT", line_path, "json", {"quantity": 2}),
            ("DELETE", line_path, "params", {}),
            ("POST", services_path, "json", service),
            ("PUT", service_path, "json", service),
            ("DELETE", service_path, "json", {}),
        ]
        for method, path, input_key, payload in mutations:
            data = {"revision": stale["revision"], **payload}
            for identity in ({}, {"checkout_id": "not-a-uuid"}):
                invalid_body = {**data, **identity}
                invalid = client.request(
                    method,
                    path,
                    headers=headers,
                    json=invalid_body if input_key == "json" else None,
                    params=invalid_body if input_key == "params" else None,
                )
                assert invalid.status_code == 422, invalid.text
            stale_body = {**data, "checkout_id": stale["checkout_id"]}
            rejected = client.request(
                method,
                path,
                headers=headers,
                json=stale_body if input_key == "json" else None,
                params=stale_body if input_key == "params" else None,
            )
            assert rejected.status_code == 409, rejected.text
            assert rejected.json()["detail"] == {
                "code": "cart_changed",
                "revision": current["revision"],
            }
        unchanged = client.get("/api/cart").json()
        for field in ("checkout_id", "revision", "lines", "services"):
            assert unchanged[field] == current[field]


@pytest.mark.parametrize("pending", [False, True], ids=["empty", "pending-payment"])
def test_login_preserves_member_cart_unless_empty_guest_cart_has_pending_pay(
    checkout_data: tuple[TestClient, str, list[int]], pending: bool
) -> None:
    _, sku, stores = checkout_data
    credentials = {"email": f"{sku}@example.test", "password": "local-test"}
    with Session(database_engine()) as db, db.begin():
        db.add(
            User(email=credentials["email"], password_hash=passwords.hash("local-test"))
        )

    with TestClient(app, base_url=origin, client=(sku, 5000)) as client:
        login = client.post("/api/auth/login", headers=headers, json=credentials)
        assert login.status_code == 200, login.text
        member = client.get("/api/cart").json()
        line_path = f"/api/cart/lines/{sku}"
        edit = client.put(
            line_path,
            headers=headers,
            json={
                "checkout_id": member["checkout_id"],
                "revision": member["revision"],
                "quantity": 1,
            },
        )
        assert edit.status_code == 200, edit.text
        member = edit.json()
        assert client.post("/api/logout", headers=headers).status_code == 204
        guest = client.get("/api/cart").json()
        assert guest["checkout_id"] != member["checkout_id"]
        assert guest["lines"] == []

        if pending:
            purchase = pay_request(client, sku, 2, pickup_store_id=stores[0])
            guest = client.get("/api/cart").json()
            pay_headers = {**headers, "Idempotency-Key": "guest-pending"}
            paid = client.post("/api/orders", headers=pay_headers, json=purchase)
            assert paid.status_code == 201, paid.text
            removed = client.delete(
                line_path,
                headers=headers,
                params={
                    "checkout_id": purchase["checkout_id"],
                    "revision": purchase["revision"],
                },
            )
            assert removed.status_code == 200, removed.text
            assert removed.json()["lines"] == []

        login = client.post("/api/auth/login", headers=headers, json=credentials)
        assert login.status_code == 200, login.text
        active = client.get("/api/cart").json()
        if pending:
            assert active["checkout_id"] == guest["checkout_id"]
            replay = client.post("/api/orders", headers=pay_headers, json=purchase)
            assert replay.status_code == 201, replay.text
            assert replay.json()["order_id"] == paid.json()["order_id"]
        else:
            assert active["checkout_id"] == member["checkout_id"]
            assert active["revision"] == member["revision"]
            assert active["lines"] == member["lines"]


@pytest.mark.parametrize("guest_pending", [False, True])
@pytest.mark.parametrize("member_state", ["pending", "checking"])
def test_login_keeps_member_payment_live_with_populated_guest_cart(
    checkout_data: tuple[TestClient, str, list[int]],
    guest_pending: bool,
    member_state: str,
) -> None:
    client, sku, stores = checkout_data
    credentials = {"email": f"{sku}@example.test", "password": "local-test"}
    with Session(database_engine()) as db, db.begin():
        db.add(
            User(email=credentials["email"], password_hash=passwords.hash("local-test"))
        )
    login = client.post("/api/auth/login", headers=headers, json=credentials)
    assert login.status_code == 200
    member = pay_request(
        client, sku, 1, pickup_store_id=stores[0], pickup_slot_id=pickup_slot(stores[0])
    )
    member_headers = {**headers, "Idempotency-Key": "member-pending"}
    first = client.post("/api/orders", headers=member_headers, json=member)
    assert first.status_code == 201, first.text
    assert client.post("/api/logout", headers=headers).status_code == 204
    guest = pay_request(
        client, sku, 1, pickup_store_id=stores[1], pickup_slot_id=pickup_slot(stores[1])
    )
    guest_headers = {**headers, "Idempotency-Key": "guest-pending"}
    if guest_pending:
        other = client.post("/api/orders", headers=guest_headers, json=guest)
        assert other.status_code == 201, other.text
    if member_state == "checking":
        make_overdue(UUID(first.json()["order_id"]))
        assert expire_due(database_engine()) == 1
    login = client.post("/api/auth/login", headers=headers, json=credentials)
    assert login.status_code == 200
    assert client.get("/api/cart").json()["checkout_id"] == member["checkout_id"]
    replay = client.post("/api/orders", headers=member_headers, json=member)
    assert replay.json()["order_id"] == first.json()["order_id"]
    assert replay.json()["state"] == member_state
    conflict = client.post(
        "/api/orders", headers={**headers, "Idempotency-Key": "new"}, json=member
    )
    assert conflict.json()["detail"]["code"] == "payment_unresolved"
    attempt = client.post("/api/orders", headers=guest_headers, json=guest)
    if guest_pending:
        assert attempt.json()["order_id"] == other.json()["order_id"]
    else:
        assert attempt.status_code == 404


def test_pickup_quote_rate_outage_and_immutable_rounding(
    checkout_data: tuple[TestClient, str, list[int]],
) -> None:
    client, sku, stores = checkout_data
    engine = database_engine()
    cart = client.get("/api/cart").json()
    cart = client.put(
        f"/api/cart/lines/{sku}",
        headers=headers,
        json={
            "checkout_id": cart["checkout_id"],
            "revision": cart["revision"],
            "quantity": 2,
        },
    ).json()
    request = {
        "checkout_id": cart["checkout_id"],
        "revision": cart["revision"],
        "locale": "en",
        "pickup_store_id": stores[1],
    }
    with Session(engine) as db:
        today = database_time(db).astimezone(local_time).date()
        product_id = db.scalar(select(Product.id).where(Product.slug == sku))
        assert product_id is not None
        db.add(
            ProductTranslation(
                product_id=product_id,
                locale="en",
                name=sku,
                description="",
            )
        )
        db.commit()
    source = f"fake-{sku}"
    detail_path = f"/api/bikes/{sku}?locale=en"

    class FakeRate:
        current: RateObservation | None = None

        def fetch(self) -> RateObservation:
            if self.current is None:
                raise OSError("offline")
            return self.current

    adapter = FakeRate()
    assert not refresh_rate(engine, adapter)
    response = client.post("/api/quotes", headers=headers, json=request)
    assert response.status_code == 503
    assert response.headers["Retry-After"] == "60"
    assert client.get(detail_path).json()["variants"][0]["price_usd_minor"] is None
    local_body = pay_request(client, sku, 2, pickup_store_id=stores[1])
    adapter.current = RateObservation(source, today - timedelta(days=1), Decimal(25000))
    assert refresh_rate(engine, adapter)
    adapter.current = None
    assert not refresh_rate(engine, adapter)
    response = client.post("/api/quotes", headers=headers, json=request)
    assert response.status_code == 201
    frozen = response.json()
    assert frozen["rate_stale"]
    assert frozen["transfer_days"] == [3, 5]
    assert [line["store_id"] for line in frozen["allocations"]] == list(
        reversed(stores)
    )
    assert frozen["total_minor"] == 52_002
    detail = client.get(detail_path).json()
    assert detail["variants"][0]["price_usd_minor"] == 26_001
    assert detail["usd_rate"] == {
        "source": source,
        "effective_on": (today - timedelta(days=1)).isoformat(),
        "vnd_per_usd": "25000",
    }

    adapter.current = RateObservation(source, today, Decimal("26000.0000004"))
    assert refresh_rate(engine, adapter)
    newer = client.post("/api/quotes", headers=headers, json=request).json()
    assert newer["rate_id"] != frozen["rate_id"]
    assert not newer["rate_stale"]
    assert newer["total_minor"] == 50_000
    changed = client.post(
        "/api/orders",
        headers={**headers, "Idempotency-Key": "changed-usd"},
        json={**local_body, "quote_id": frozen["quote_id"]},
    )
    assert changed.status_code == 409
    assert changed.json()["detail"]["code"] == "quote_changed"
    cards = client.get("/api/bikes?locale=en&limit=100").json()
    card = next(item for item in cards if item["slug"] == sku)
    assert card["from_price_usd_minor"] == 25_000
    assert card["usd_rate"]["vnd_per_usd"] == "26000.0000004"
    cart = client.get("/api/cart", headers=headers).json()
    assert cart["usd_rate"] == card["usd_rate"]
    local = client.post(
        "/api/quotes", headers=headers, json={**request, "locale": "vi"}
    ).json()
    assert local["rate_id"] is None
    assert local["total_minor"] == 13_000_250
    with Session(engine) as db:
        saved = db.scalar(select(Quote).where(Quote.id == frozen["quote_id"]))
        assert saved is not None
        assert saved.snapshot["quote"] == frozen
        variant_id = db.scalar(select(Variant.id).where(Variant.sku == sku))
        assert list(
            db.scalars(select(Inventory.held).where(Inventory.variant_id == variant_id))
        ) == [0, 0]
    unchanged = client.post(
        "/api/orders",
        headers={**headers, "Idempotency-Key": "unchanged-vnd"},
        json=local_body,
    )
    assert unchanged.status_code == 201, unchanged.text
    detail = client.get(f"/api/orders/{unchanged.json()['order_id']}").json()
    assert detail["currency"] == "VND" and detail["total_minor"] == 13_000_250


def age_rates(days: int) -> None:
    with Session(database_engine()) as db, db.begin():
        db.execute(
            update(ExchangeRate).values(
                effective_on=ExchangeRate.effective_on - timedelta(days=days)
            )
        )


def test_services_come_with_the_rate_that_checkout_charges_them_by(
    checkout_data: tuple[TestClient, str, list[int]],
) -> None:
    client, sku, _ = checkout_data
    with Session(database_engine()) as db, db.begin():
        today = database_time(db).astimezone(local_time).date()
        db.add(
            ExchangeRate(
                source=f"fake-{sku}", effective_on=today, vnd_per_usd=Decimal(25000)
            )
        )
    try:
        rate = client.get("/api/services").json()["usd_rate"]
    finally:
        with Session(database_engine()) as db, db.begin():
            db.execute(delete(ExchangeRate).where(ExchangeRate.source == f"fake-{sku}"))
    assert rate == {
        "source": f"fake-{sku}",
        "effective_on": today.isoformat(),
        "vnd_per_usd": "25000",
    }


def test_card_checkout_refuses_a_usd_rate_past_its_age_limit(
    checkout_data: tuple[TestClient, str, list[int]],
) -> None:
    client, sku, stores = checkout_data
    engine = database_engine()
    with Session(engine) as db, db.begin():
        today = database_time(db).astimezone(local_time).date()
        db.add(
            ExchangeRate(
                source=f"fake-{sku}", effective_on=today, vnd_per_usd=Decimal(25000)
            )
        )
    store = stores[0]
    slot = pickup_slot(store)
    # Every stored rate moves, so the newest one is the one being aged.
    age_rates(3)
    try:
        body = pay_request(
            client, sku, 1, pickup_store_id=store, pickup_slot_id=slot, locale="en"
        )
        request = {
            "checkout_id": body["checkout_id"],
            "revision": body["revision"],
            "locale": "en",
            "pickup_store_id": store,
            "pickup_slot_id": slot,
        }
        age_rates(1)
        quote = client.post("/api/quotes", headers=headers, json=request)
        assert quote.status_code == 503, quote.text
        assert quote.json()["detail"]["code"] == "exchange_rate_unavailable"
        with Session(engine) as db:
            orders = db.scalar(select(func.count()).select_from(Order))
        placed = client.post(
            "/api/orders",
            headers={**headers, "Idempotency-Key": "stale-usd"},
            json=body,
        )
        assert placed.status_code == 503, placed.text
        assert placed.json()["detail"]["code"] == "exchange_rate_unavailable"
        with Session(engine) as db:
            assert db.scalar(select(func.count()).select_from(Order)) == orders
        local = client.post(
            "/api/quotes", headers=headers, json={**request, "locale": "vi"}
        )
        assert local.status_code == 201, local.text
    finally:
        age_rates(-4)


def pickup_slot(store: int) -> int:
    with Session(database_engine()) as db, db.begin():
        start = database_time(db) + timedelta(days=2)
        slot = PickupSlot(
            store_id=store,
            starts_at=start,
            ends_at=start + timedelta(hours=1),
            capacity=1,
        )
        db.add(slot)
        db.flush()
        return slot.id


def test_local_pickup_requires_a_slot_only_for_final_quote(
    checkout_data: tuple[TestClient, str, list[int]],
) -> None:
    client, sku, stores = checkout_data
    body = pay_request(
        client, sku, 1, pickup_store_id=stores[0], pickup_slot_id=pickup_slot(stores[0])
    )
    request = {
        "checkout_id": body["checkout_id"],
        "revision": body["revision"],
        "locale": "vi",
        "pickup_store_id": stores[0],
    }
    preview = client.post("/api/quotes/preview", headers=headers, json=request)
    assert preview.status_code == 200, preview.text
    assert preview.json()["first_pickup_slot_id"] is not None
    final = client.post("/api/quotes", headers=headers, json=request)
    assert final.status_code == 409, final.text
    assert final.json()["detail"]["code"] == "slot_unavailable"


def pay_request(
    client: Client,
    sku: str,
    quantity: int,
    **destination: int | str | list[str],
) -> dict[str, str | int]:
    cart = client.get("/api/cart").json()
    cart = client.put(
        f"/api/cart/lines/{sku}",
        headers=headers,
        json={
            "checkout_id": cart["checkout_id"],
            "revision": cart["revision"],
            "quantity": quantity,
        },
    ).json()
    response = client.post(
        "/api/quotes",
        headers=headers,
        json={
            "checkout_id": cart["checkout_id"],
            "revision": cart["revision"],
            "locale": "vi",
            **destination,
        },
    )
    assert response.status_code == 201, response.text
    return {
        "checkout_id": str(cart["checkout_id"]),
        "revision": int(cart["revision"]),
        "quote_id": str(response.json()["quote_id"]),
        "email": "buyer@example.test",
        "name": "Buyer",
        # Its own number: open cash orders are counted per phone.
        "phone": f"+1000123{uuid4().int % 10**8:08d}",
    }


def test_one_address_cannot_keep_placing_orders(
    checkout_data: tuple[TestClient, str, list[int]], monkeypatch: pytest.MonkeyPatch
) -> None:
    _, sku, stores = checkout_data

    class Clock(datetime):
        minute_now = 0

        @classmethod
        def now(cls, tz: tzinfo | None = None) -> "Clock":
            return cls(2031, 1, 1, 9, cls.minute_now, tzinfo=tz)

    monkeypatch.setattr("tori.auth.datetime", Clock)
    monkeypatch.setenv("TORI_ORDERS_PER_HALF_HOUR", "2")
    codes = []
    # A new visitor each time: new cookies do not avoid the limit.
    for minute in (0, 14, 29, 30):
        Clock.minute_now = minute
        with TestClient(app, base_url=origin, client=(sku, 5000)) as client:
            body = pay_request(
                client,
                sku,
                1,
                pickup_store_id=stores[0],
                pickup_slot_id=pickup_slot(stores[0]),
            )
            answer = client.post(
                "/api/orders",
                headers={**headers, "Idempotency-Key": f"{sku}-{minute}"},
                json={**body, "revision": 999},
            )
        codes.append(answer.status_code)
    assert codes[:2] == [codes[0]] * 2 and codes[0] != 429
    assert codes[2] == 429 and answer.status_code == codes[0]
    with TestClient(app, base_url=origin, client=(f"other-{sku}", 5000)) as client:
        assert client.post("/api/orders", headers=headers, json={}).status_code == 422


def test_pay_pins_the_reviewed_photo_and_finishes_can_share_a_model(
    checkout_data: tuple[TestClient, str, list[int]],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client, sku, stores = checkout_data
    with Session(database_engine()) as db, db.begin():
        product = db.scalar(select(Product).where(Product.slug == sku))
        assert product is not None
        product_id, bike_id = product.id, product.bike_id
        finish = db.get(ProductFinish, (product_id, "black"))
        assert finish is not None
        with pytest.raises(IntegrityError), db.begin_nested():
            finish.paint_hex = "#INVALID"
            db.flush()
        finish.paint_hex = "#262626"
        db.add_all(
            [
                ProductFinish(product_id=product_id, name="red", paint_hex="#b61425"),
                ProductTranslation(
                    product_id=product_id,
                    locale="vi",
                    name=sku,
                    description="",
                ),
            ]
        )
        photo = ProductMedia(
            product_id=product_id,
            finish_name="black",
            version="v1",
            poster_path="/fixture/black-v1.webp",
            angle_paths=[],
            rights_record="fixture",
            photo_reviewed_at=database_time(db),
        )
        db.add(photo)
        db.flush()
        photo_id = photo.id
        gallery_photo = ProductPhoto(
            product_id=product_id, position=0, alt_vi="Khung xe", alt_en="Frame"
        )
        db.add(gallery_photo)
        db.flush()
        gallery_id = gallery_photo.id
        with pytest.raises(IntegrityError), db.begin_nested():
            db.add(
                ProductMedia(
                    product_id=product_id,
                    finish_name="black",
                    version="no-still",
                    poster_path=" ",
                    angle_paths=[],
                    rights_record="fixture",
                )
            )
            db.flush()
    detail = client.get(f"/api/bikes/{sku}").json()
    assert detail["media"]["id"] == photo_id
    assert detail["media"]["glb_path"] is None
    assert detail["variants"][0]["paint_hex"] == "#262626"

    body = pay_request(
        client, sku, 1, pickup_store_id=stores[0], pickup_slot_id=pickup_slot(stores[0])
    )
    response = client.post(
        "/api/orders", headers={**headers, "Idempotency-Key": "photo-v1"}, json=body
    )
    assert response.status_code == 201, response.text
    order_id = UUID(response.json()["order_id"])

    with Session(database_engine()) as db, db.begin():
        now = database_time(db)
        uploaded = db.get(ProductPhoto, gallery_id)
        assert uploaded is not None
        uploaded.retired = True
        uploaded.alt_en = "Changed catalogue alt text"
        db.add(
            ProductPhoto(
                product_id=product_id, position=0, alt_vi="Ảnh mới", alt_en="New photo"
            )
        )
        db.add_all(
            [
                ProductMedia(
                    product_id=product_id,
                    finish_name=finish_name,
                    version=version,
                    poster_path=f"/fixture/{finish_name}-{version}.webp",
                    angle_paths=[],
                    glb_path="/fixture/shared.glb",
                    rights_record="fixture",
                    photo_reviewed_at=now,
                    reviewed_at=now,
                )
                for finish_name, version in (("black", "v2"), ("red", "v1"))
            ]
        )
        db.add(
            Variant(
                product_id=product_id,
                bike_id=bike_id,
                sku=f"{sku}-red",
                size="M",
                finish="red",
                options={"size": "M", "finish": "red"},
                price_vnd=6_500_125,
            )
        )
    variants = client.get(f"/api/bikes/{sku}").json()["variants"]
    versions = {item["finish"]: item["media"] for item in variants}
    assert versions["black"]["version"] == "v2"
    assert versions["red"]["version"] == "v1"
    assert (
        versions["black"]["glb_path"]
        == versions["red"]["glb_path"]
        == "/fixture/shared.glb"
    )

    with Session(database_engine()) as db:
        line = db.scalar(select(OrderLine).where(OrderLine.order_id == order_id))
        assert line is not None and line.media_id == photo_id
        assert line.options == {"size": "M", "finish": "black"}
        assert line.photos == [
            {
                "url": f"/api/catalogue/photos/{gallery_id}",
                "alt_vi": "Khung xe",
                "alt_en": "Frame",
            }
        ]
        previous = db.get(ProductMedia, line.media_id)
        assert previous is not None and previous.poster_path == "/fixture/black-v1.webp"
        hold_variant = db.scalar(
            select(HoldLine.variant_id).join(Hold).where(Hold.order_id == order_id)
        )
        assert hold_variant == line.variant_id
    # The retired photo stays readable for the buyer of the order, not for others.
    (tmp_path / f"{gallery_id}.jpg").write_bytes(b"jpeg")
    monkeypatch.setenv("TORI_PRODUCT_PHOTO_DIR", str(tmp_path))
    url = f"/api/catalogue/photos/{gallery_id}"
    assert client.get(url).status_code == 200
    assert TestClient(app, base_url=origin).get(url).status_code == 404
    # Assistant cards show an upload instead of the catalogue's own file.
    with Session(database_engine()) as db:
        (card,) = search(db, Search(keywords=sku), "vi")
    assert card.poster_path is not None and card.poster_path != url
    assert card.poster_path.startswith("/api/catalogue/photos/")


def make_overdue(order_id: UUID) -> None:
    with Session(database_engine()) as db, db.begin():
        order = db.get(Order, order_id)
        assert order is not None
        order.deadline = database_time(db) - timedelta(seconds=1)


@pytest.mark.parametrize("quantity", [1, 2])
def test_two_buyers_race_real_inventory(
    checkout_data: tuple[TestClient, str, list[int]],
    quantity: int,
) -> None:
    first, sku, stores = checkout_data
    if quantity == 1:
        with Session(database_engine()) as db, db.begin():
            variant_id = db.scalar(select(Variant.id).where(Variant.sku == sku))
            assert variant_id is not None
            stock = db.get(Inventory, (stores[0], variant_id, "unverified"))
            assert stock is not None
            stock.lot = "older-lot"
            db.add(
                Inventory(
                    store_id=stores[0],
                    variant_id=variant_id,
                    lot="replacement-lot",
                    on_hand=1,
                )
            )
    destination = {"pickup_store_id": stores[0]}
    both = Barrier(2)

    def pay_in_tab(client: TestClient, body: dict[str, str | int]) -> int:
        both.wait(timeout=5)
        response = client.post(
            "/api/orders", headers={**headers, "Idempotency-Key": "pay-race"}, json=body
        )
        return int(response.status_code)

    with (
        TestClient(app, base_url=origin) as second,
        ThreadPoolExecutor(max_workers=2) as pool,
    ):
        first_destination = destination.copy()
        second_destination = destination.copy()
        if quantity == 1:
            first_destination["pickup_slot_id"] = pickup_slot(stores[0])
            second_destination["pickup_slot_id"] = pickup_slot(stores[0])
        first_body = pay_request(first, sku, quantity, **first_destination)
        second_body = pay_request(second, sku, quantity, **second_destination)
        results = [
            pool.submit(pay_in_tab, client, body)
            for client, body in [(first, first_body), (second, second_body)]
        ]
        assert sorted(result.result() for result in results) == (
            [201, 201] if quantity == 1 else [201, 409]
        )
    with Session(database_engine()) as db:
        stocks = list(
            db.scalars(
                select(Inventory)
                .join(Variant, Variant.id == Inventory.variant_id)
                .where(Variant.sku == sku)
                .order_by(Inventory.store_id, Inventory.lot)
            )
        )
        if quantity == 1:
            assert [(stock.lot, stock.held) for stock in stocks] == [
                ("older-lot", 1),
                ("replacement-lot", 1),
                ("unverified", 0),
            ]
            # In the order they got the stock: the second takes the next lot.
            lots = db.scalars(
                select(OrderUnit.lot)
                .join(OrderLine)
                .join(Order, Order.id == OrderLine.order_id)
                .where(OrderLine.sku == sku)
                .order_by(Order.snapshot["reserved_at"].astext)
            )
            assert list(lots) == ["older-lot", "replacement-lot"]
        else:
            assert [(stock.on_hand, stock.held) for stock in stocks] == [(1, 1), (1, 1)]


def set_stock(sku: str, on_hand: dict[int, int]) -> None:
    with Session(database_engine()) as db, db.begin():
        variant_id = db.scalar(select(Variant.id).where(Variant.sku == sku))
        for store, pieces in on_hand.items():
            stock = db.get(Inventory, (store, variant_id, "unverified"))
            assert stock is not None
            stock.on_hand = pieces


@pytest.mark.parametrize("way", ["pickup", "transfer", "delivery"])
def test_another_order_leaves_a_quote_alone_while_stock_is_enough(
    checkout_data: tuple[TestClient, str, list[int]], way: str
) -> None:
    first, sku, stores = checkout_data
    set_stock(sku, {stores[0]: 62, stores[1]: 0})
    if way == "delivery":
        with Session(database_engine()) as db, db.begin():
            db.add(DeliveryLocality(code=sku))
            db.flush()
            db.add(
                ShippingWeightBand(locality=sku, max_weight_grams=10_000, fee_vnd=1000)
            )
            db.add(DeliveryCoverage(locality=sku, store_id=stores[0], lead_days=2))

    def quoted(client: TestClient) -> dict[str, str | int]:
        if way == "delivery":
            return pay_request(
                client, sku, 1, delivery_locality=sku, delivery_address="Example"
            )
        if way == "transfer":
            return pay_request(client, sku, 1, pickup_store_id=stores[1])
        return pay_request(
            client,
            sku,
            1,
            pickup_store_id=stores[0],
            pickup_slot_id=pickup_slot(stores[0]),
        )

    with TestClient(app, base_url=origin) as second:
        for client, body in [(tab, quoted(tab)) for tab in (first, second)]:
            placed = client.post(
                "/api/orders", headers={**headers, "Idempotency-Key": "pay"}, json=body
            )
            assert placed.status_code == 201, placed.text
    with Session(database_engine()) as db:
        held = db.scalars(
            select(Inventory.held)
            .join(Variant, Variant.id == Inventory.variant_id)
            .where(Variant.sku == sku)
            .order_by(Inventory.store_id)
        )
        assert list(held) == [2, 0]


@pytest.mark.parametrize("lots", [1, 2])
def test_buyers_race_for_the_last_piece(
    checkout_data: tuple[TestClient, str, list[int]], lots: int
) -> None:
    first, sku, stores = checkout_data
    set_stock(sku, {stores[0]: 1, stores[1]: 0})
    if lots == 2:
        with Session(database_engine()) as db, db.begin():
            variant_id = db.scalar(select(Variant.id).where(Variant.sku == sku))
            db.add(
                Inventory(
                    store_id=stores[0],
                    variant_id=variant_id,
                    lot="older-lot",
                    on_hand=1,
                )
            )
    together = Barrier(lots + 1)

    def pay(client: TestClient, body: dict[str, str | int]) -> tuple[int, str | None]:
        together.wait(timeout=5)
        answer = client.post(
            "/api/orders", headers={**headers, "Idempotency-Key": "last"}, json=body
        )
        return answer.status_code, answer.json().get("detail", {}).get("code")

    with (
        TestClient(app, base_url=origin) as second,
        TestClient(app, base_url=origin) as third,
        ThreadPoolExecutor(max_workers=3) as pool,
    ):
        ready = [
            (
                client,
                pay_request(
                    client,
                    sku,
                    1,
                    pickup_store_id=stores[0],
                    pickup_slot_id=pickup_slot(stores[0]),
                ),
            )
            for client in (first, second, third)[: lots + 1]
        ]
        results = [pool.submit(pay, client, body) for client, body in ready]
        assert sorted(result.result(timeout=10) for result in results) == [
            *[(201, None)] * lots,
            (409, "stock_unavailable"),
        ]
    with Session(database_engine()) as db:
        held = db.scalars(
            select(Inventory.held)
            .join(Variant, Variant.id == Inventory.variant_id)
            .where(Variant.sku == sku, Inventory.store_id == stores[0])
        )
        assert list(held) == [1] * lots


@pytest.mark.parametrize(
    ("quoted", "left", "local", "code"),
    [
        # Fewer pieces than the customer asked for.
        ((62, 0), (1, 0), True, "stock_unavailable"),
        # In stock at the store, now only by transfer.
        ((62, 62), (1, 62), True, "transfer_slot_unavailable"),
        # By transfer, now in stock at the store.
        ((1, 62), (62, 62), False, "quote_changed"),
        # Still by transfer, but one more piece has to travel.
        ((1, 62), (0, 62), False, "quote_changed"),
    ],
)
def test_stock_change_that_alters_the_offer_refuses_the_quote(
    checkout_data: tuple[TestClient, str, list[int]],
    quoted: tuple[int, int],
    left: tuple[int, int],
    local: bool,
    code: str,
) -> None:
    client, sku, stores = checkout_data
    set_stock(sku, dict(zip(stores, quoted, strict=True)))
    destination = {"pickup_store_id": stores[0]}
    if local:
        destination["pickup_slot_id"] = pickup_slot(stores[0])
    body = pay_request(client, sku, 2, **destination)
    set_stock(sku, dict(zip(stores, left, strict=True)))
    refused = client.post(
        "/api/orders", headers={**headers, "Idempotency-Key": "changed"}, json=body
    )
    assert refused.status_code == 409, refused.text
    assert refused.json()["detail"]["code"] == code


def test_expiry_races_confirmation_and_kept_fence(
    checkout_data: tuple[TestClient, str, list[int]],
) -> None:
    client, sku, stores = checkout_data
    slot_id = pickup_slot(stores[0])
    body = pay_request(
        client, sku, 1, pickup_store_id=stores[0], pickup_slot_id=slot_id
    )
    key = {**headers, "Idempotency-Key": "first"}
    response = client.post("/api/orders", headers=key, json=body)
    assert response.status_code == 201, response.text
    order_id = UUID(response.json()["order_id"])
    make_overdue(order_id)
    engine = database_engine()
    both = Barrier(2)
    intent_id = f"capture-{sku}"

    def sweep() -> int:
        both.wait(timeout=5)
        return expire_due(engine)

    def confirm() -> str:
        with Session(engine) as db, db.begin():
            both.wait(timeout=5)
            return decide_capture(db, order_id, intent_id, 6_500_125, "VND")

    with ThreadPoolExecutor(max_workers=2) as pool:
        swept = pool.submit(sweep)
        confirmed = pool.submit(confirm)
        assert confirmed.result() == "sale"
        assert swept.result() in (0, 1)

    with Session(engine) as db, db.begin():
        assert decide_capture(db, order_id, intent_id, 6_500_125, "VND") == "sale"
        assert (
            decide_capture(db, order_id, f"extra-{sku}", 6_500_125, "VND") == "reversal"
        )
        assert (
            db.scalar(select(Hold.state).where(Hold.order_id == order_id)) == "released"
        )
        assert (
            db.scalar(select(Appointment.state).where(Appointment.order_id == order_id))
            == "booked"
        )
        operations = list(
            db.scalars(
                select(StockMovement.operation).where(
                    StockMovement.order_id == order_id
                )
            )
        )
        assert sorted(operations) == ["consume", "hold", "release"]
        assert (
            db.scalar(
                select(OutboxJob.operation_key).where(
                    OutboxJob.order_id == order_id, OutboxJob.kind == "confirm_order"
                )
            )
            is not None
        )
    assert client.post("/api/orders", headers=key, json=body).json()["state"] == "kept"
    rejected = client.post(
        "/api/orders", headers={**headers, "Idempotency-Key": "second"}, json=body
    )
    assert rejected.status_code == 409
    assert rejected.json()["detail"]["code"] == "checkout_kept"


def test_expired_attempt_fences_replacement_until_verified(
    checkout_data: tuple[TestClient, str, list[int]],
) -> None:
    client, sku, stores = checkout_data
    body = pay_request(client, sku, 2, pickup_store_id=stores[0])
    first = {**headers, "Idempotency-Key": "first"}
    second = {**headers, "Idempotency-Key": "second"}
    response = client.post("/api/orders", headers=first, json=body)
    assert response.status_code == 201, response.text
    order_id = UUID(response.json()["order_id"])
    assert client.get("/api/cart").json()["pending_order_id"] == str(order_id)
    with TestClient(client.app) as stranger:
        assert stranger.get("/api/cart").json()["pending_order_id"] is None
        assert stranger.get(f"/api/orders/{order_id}").status_code == 401
    make_overdue(order_id)
    fresh = pay_request_after_sweep(client, body, stores[0])
    retry = client.post("/api/orders", headers=first, json=body)
    assert retry.json()["state"] == "checking"
    assert retry.json()["order_id"] == str(order_id)
    blocked = client.post("/api/orders", headers=second, json=fresh)
    assert blocked.json()["detail"]["code"] == "payment_unresolved"

    engine = database_engine()
    with Session(engine) as db, db.begin():
        close_without_capture(db, order_id)
    replacement = client.post("/api/orders", headers=second, json=fresh)
    assert replacement.status_code == 201, replacement.text
    with Session(engine) as db, db.begin():
        assert (
            decide_capture(db, order_id, f"old-{sku}", 13_000_250, "VND") == "reversal"
        )
        assert (
            decide_capture(
                db,
                UUID(replacement.json()["order_id"]),
                f"new-{sku}",
                13_000_250,
                "VND",
            )
            == "sale"
        )


def pay_request_after_sweep(
    client: TestClient,
    body: dict[str, str | int],
    store_id: int,
) -> dict[str, str | int]:
    assert expire_due(database_engine()) == 1
    quote = client.post(
        "/api/quotes",
        headers=headers,
        json={
            "checkout_id": body["checkout_id"],
            "revision": body["revision"],
            "locale": "vi",
            "pickup_store_id": store_id,
        },
    )
    assert quote.status_code == 201, quote.text
    return {**body, "quote_id": str(quote.json()["quote_id"])}


def test_late_delivery_coverage_removed_reverses_entire_capture(
    checkout_data: tuple[TestClient, str, list[int]],
) -> None:
    client, sku, stores = checkout_data
    engine = database_engine()
    with Session(engine) as db, db.begin():
        db.add(DeliveryLocality(code=sku))
        db.flush()
        db.add(
            ShippingWeightBand(locality=sku, max_weight_grams=10_000, fee_vnd=150000)
        )
        db.add(DeliveryCoverage(locality=sku, store_id=stores[1], lead_days=2))
    body = pay_request(
        client, sku, 1, delivery_locality=sku, delivery_address="Example address"
    )
    response = client.post(
        "/api/orders", headers={**headers, "Idempotency-Key": "delivery"}, json=body
    )
    assert response.status_code == 201, response.text
    order_id = UUID(response.json()["order_id"])
    make_overdue(order_id)
    with Session(engine) as db, db.begin():
        db.get(DeliveryLocality, sku, with_for_update=True)
        coverage = db.get(DeliveryCoverage, (sku, stores[1]), with_for_update=True)
        assert coverage is not None
        coverage.active = False
    intent_id = f"route-{sku}"
    with Session(engine) as db, db.begin():
        assert decide_capture(db, order_id, intent_id, 6_650_125, "VND") == "reversal"
    with Session(engine) as db, db.begin():
        assert decide_capture(db, order_id, intent_id, 6_650_125, "VND") == "reversal"
        decision = db.get(CaptureDecision, intent_id)
        assert decision is not None and decision.amount_minor == 6_650_125
        stocks = list(
            db.scalars(
                select(Inventory)
                .join(Variant, Variant.id == Inventory.variant_id)
                .where(Variant.sku == sku)
            )
        )
        assert [(row.on_hand, row.held) for row in stocks] == [(1, 0), (1, 0)]


def test_late_split_capture_respects_other_buyers_hold(
    checkout_data: tuple[TestClient, str, list[int]],
) -> None:
    client, sku, stores = checkout_data
    engine = database_engine()
    with Session(engine) as db, db.begin():
        variant_id = db.scalar(select(Variant.id).where(Variant.sku == sku))
        assert variant_id is not None
        stock = db.get(Inventory, (stores[1], variant_id, "unverified"))
        assert stock is not None
        stock.lot = "older-lot"
    body = pay_request(client, sku, 2, pickup_store_id=stores[0])
    response = client.post(
        "/api/orders", headers={**headers, "Idempotency-Key": "original"}, json=body
    )
    assert response.status_code == 201, response.text
    order_id = UUID(response.json()["order_id"])
    make_overdue(order_id)
    assert expire_due(engine) == 1
    with Session(engine) as db, db.begin():
        db.add(
            Inventory(
                store_id=stores[1],
                variant_id=variant_id,
                lot="replacement-lot",
                on_hand=1,
            )
        )
    with TestClient(app, base_url=origin) as other:
        slot = pickup_slot(stores[1])
        second = pay_request(
            other, sku, 1, pickup_store_id=stores[1], pickup_slot_id=slot
        )
        response = other.post(
            "/api/orders", headers={**headers, "Idempotency-Key": "other"}, json=second
        )
        assert response.status_code == 201, response.text
    with Session(engine) as db, db.begin():
        assert (
            decide_capture(db, order_id, f"late-{sku}", 13_000_250, "VND") == "reversal"
        )
        stocks = list(
            db.scalars(
                select(Inventory)
                .join(Variant, Variant.id == Inventory.variant_id)
                .where(Variant.sku == sku)
                .order_by(Inventory.store_id, Inventory.lot)
            )
        )
        assert [(row.lot, row.on_hand, row.held) for row in stocks] == [
            ("unverified", 1, 0),
            ("older-lot", 1, 1),
            ("replacement-lot", 1, 0),
        ]


def test_confirmation_samples_database_time_after_waiting_for_slot(
    checkout_data: tuple[TestClient, str, list[int]],
) -> None:
    client, sku, stores = checkout_data
    slot_id = pickup_slot(stores[0])
    body = pay_request(
        client, sku, 1, pickup_store_id=stores[0], pickup_slot_id=slot_id
    )
    response = client.post(
        "/api/orders", headers={**headers, "Idempotency-Key": "wait"}, json=body
    )
    assert response.status_code == 201, response.text
    order_id = UUID(response.json()["order_id"])
    engine = database_engine()
    with Session(engine) as db, db.begin():
        order = db.get(Order, order_id)
        assert order is not None
        deadline = database_time(db) + timedelta(seconds=2)
        order.deadline = deadline

    backend_pid: Future[int] = Future()

    def confirm() -> str:
        with Session(engine) as db, db.begin():
            pid = db.scalar(select(func.pg_backend_pid()))
            assert isinstance(pid, int)
            backend_pid.set_result(pid)
            return decide_capture(db, order_id, f"wait-{sku}", 6_500_125, "VND")

    with ThreadPoolExecutor(max_workers=1) as pool:
        with Session(engine) as blocker, blocker.begin():
            blocker.get(PickupSlot, slot_id, with_for_update=True)
            result = pool.submit(confirm)
            pid = backend_pid.result(timeout=5)
            while database_time(blocker) < deadline:
                blocker.execute(text("SELECT pg_stat_clear_snapshot()"))
                waiting = blocker.scalar(
                    text(
                        "SELECT wait_event_type FROM pg_stat_activity WHERE pid = :pid"
                    ),
                    {"pid": pid},
                )
                if waiting == "Lock":
                    break
                blocker.execute(text("SELECT pg_sleep(0.01)"))
            else:
                pytest.fail("Confirmation did not reach the locked slot before expiry")
            blocker.execute(
                text(
                    "SELECT pg_sleep(greatest(0, extract(epoch FROM :deadline - clock_timestamp())) + 0.02)"
                ),
                {"deadline": deadline},
            )
        assert result.result(timeout=5) == "sale"

    with Session(engine) as db:
        assert (
            db.scalar(select(Hold.state).where(Hold.order_id == order_id)) == "released"
        )
        assert (
            db.scalar(select(Appointment.state).where(Appointment.order_id == order_id))
            == "booked"
        )


def start_guest(client: TestClient) -> None:
    """Looking at the empty cart starts no guest session; this does."""
    response = client.post("/api/bookings/assessment-session", headers=headers)
    assert response.status_code == 204, response.text


def order_mails(order_id: UUID) -> list[MailMessage]:
    """Run the mail worker dry and return what it sent about this order."""
    mail = FakeMailtrap()
    while deliver_mail(database_engine(), mail):
        pass
    link = f"{origin}/orders/{order_id}"
    return [item for item in mail.messages if item.link == link]


def purposes(order_id: UUID) -> list[str]:
    return [item.purpose for item in order_mails(order_id)]


def staff_login(client: TestClient, store: int | None) -> UUID:
    email = f"{uuid4().hex}@example.test"
    with Session(database_engine()) as db, db.begin():
        # Every test client shares one address, so earlier tests would spend the limit.
        db.execute(delete(LoginLimit))
        user = User(
            email=email,
            password_hash=passwords.hash("local-test"),
            role="staff" if store is not None else "admin",
            store_id=store,
        )
        db.add(user)
        db.flush()
        user_id = user.id
    response = client.post(
        "/api/auth/login",
        headers=headers,
        json={"email": email, "password": "local-test"},
    )
    assert response.status_code == 200, response.text
    return user_id


def test_split_delivery_one_weight_fee_and_store_scoped_dispatch(
    checkout_data: tuple[TestClient, str, list[int]],
) -> None:
    client, sku, stores = checkout_data
    engine = database_engine()
    with Session(engine) as db, db.begin():
        db.add(DeliveryLocality(code=sku))
        db.flush()
        db.add(
            ShippingWeightBand(locality=sku, max_weight_grams=10_000, fee_vnd=150000)
        )
        db.add_all(
            [
                DeliveryCoverage(locality=sku, store_id=stores[0], lead_days=1),
                DeliveryCoverage(locality=sku, store_id=stores[1], lead_days=2),
            ]
        )
    body = pay_request(
        client, sku, 2, delivery_locality=sku, delivery_address="Example address"
    )
    response = client.post(
        "/api/orders", headers={**headers, "Idempotency-Key": "delivery"}, json=body
    )
    assert response.status_code == 201, response.text
    order_id = UUID(response.json()["order_id"])
    path = f"/api/orders/{order_id}"
    before = client.get(path).json()
    assert len(before["shipments"]) == 2
    assert len(before["lines"]) == 1 and before["lines"][0]["quantity"] == 2
    assert {unit["shipment_id"] for unit in before["units"]} == {
        row["id"] for row in before["shipments"]
    }
    assert before["fee_minor"] == 150_000
    assert before["total_minor"] == 13_150_250
    assert before["transfers"] == []
    with TestClient(app, base_url=origin) as other:
        start_guest(other)
        assert other.get(path).status_code == 404
    with Session(engine) as db, db.begin():
        assert (
            decide_capture(db, order_id, f"delivery-{sku}", 13_150_250, "VND") == "sale"
        )
    shipments = {row["store_id"]: row for row in client.get(path).json()["shipments"]}
    assert {row["status"] for row in shipments.values()} == {"preparing"}
    with TestClient(app, base_url=origin) as staff:
        staff_login(staff, stores[0])
        assert staff.get(path).status_code == 401
        desk = staff.get(f"/api/admin/orders/{order_id}")
        assert desk.status_code == 200 and desk.headers["cache-control"] == "no-store"
        scoped = desk.json()
        assert [row["store_id"] for row in scoped["shipments"]] == [stores[0]]
        assert len(scoped["units"]) == 1
        assert scoped["total_minor"] is None
        assert "net_minor" not in scoped["units"][0]
        # Searched for: the first page is full of other tests' orders by now.
        found = staff.get("/api/admin/orders", params={"q": str(order_id)})
        assert [row["id"] for row in found.json()] == [str(order_id)]
        assert staff.get("/api/admin/revenue").status_code == 403
        assert staff.get("/api/admin/users").status_code == 403
        assert client.get(f"/api/admin/orders/{order_id}").status_code == 403
        for store in stores:
            shipment_path = (
                f"/api/admin/orders/{order_id}/shipments/{shipments[store]['id']}"
            )
            response = staff.post(
                f"{shipment_path}/dispatch",
                headers=headers,
                json={"tracking": "TEST-1"},
            )
            assert response.status_code == (200 if store == stores[0] else 404)
            if store == stores[0]:
                assert response.json().get("total_minor") is None
                assert purposes(order_id) == ["confirm_order", "notify_shipped"]
                retried = staff.post(
                    f"{shipment_path}/dispatch",
                    headers=headers,
                    json={"tracking": "TEST-1"},
                )
                assert retried.status_code == 200 and purposes(order_id) == []
                delivered = staff.post(f"{shipment_path}/deliver", headers=headers)
                assert delivered.status_code == 200
                assert delivered.json()["delivered_at"] is not None
                [message] = order_mails(order_id)
                assert message.purpose == "notify_delivered"
                assert "Example address" not in f"{message.subject}{message.body}"
                staff.post(f"{shipment_path}/deliver", headers=headers)
                assert purposes(order_id) == []
    statuses = {
        row["store_id"]: row["status"] for row in client.get(path).json()["shipments"]
    }
    assert statuses == {stores[0]: "delivered", stores[1]: "preparing"}
    with TestClient(app, base_url=origin, client=("127.0.0.40", 50000)) as admin:
        staff_login(admin, None)
        report = admin.get("/api/admin/revenue")
        assert report.status_code == 200
        assert (
            next(row for row in report.json() if row["currency"] == "VND")[
                "captured_sales_minor"
            ]
            >= 13_150_250
        )


def test_desk_stock_and_role_changes_persist_and_revoke_sessions(
    checkout_data: tuple[TestClient, str, list[int]],
) -> None:
    mark = audit_mark()
    _, sku, stores = checkout_data
    with (
        TestClient(app, base_url=origin, client=("127.0.0.41", 50000)) as staff,
        TestClient(app, base_url=origin, client=("127.0.0.42", 50000)) as admin,
    ):
        staff_login(staff, stores[0])
        staff_login(admin, None)
        email = staff.get("/api/me").json()["email"]
        with Session(database_engine()) as db:
            staff_id = db.scalar(select(User.id).where(User.email == email))
        path = f"/api/admin/stock/{stores[0]}"
        stock = {
            "sku": sku,
            "lot": "test-lot",
            "action": "receive",
            "delta": 3,
            "revision": 0,
            "reason": "Delivered",
        }
        assert staff.post(path, json=stock).status_code == 403
        assert (
            staff.post(
                f"/api/admin/stock/{stores[1]}", headers=headers, json=stock
            ).status_code
            == 404
        )
        received = staff.post(path, headers=headers, json=stock)
        assert received.status_code == 200, received.text
        assert staff.post(path, headers=headers, json=stock).status_code == 409
        day = "2030-01-03"
        assert (
            staff.get(f"/api/admin/pickup-calendar/{stores[1]}/{day}").status_code
            == 404
        )
        assert (
            staff.get(f"/api/admin/workshop-calendar/{stores[1]}/{day}").status_code
            == 404
        )
        slot = {
            "store_id": stores[0],
            "starts_at": f"{day}T10:00:00+07:00",
            "ends_at": f"{day}T11:00:00+07:00",
            "capacity": 2,
        }
        assert (
            staff.post(
                "/api/admin/pickup-slots", headers=headers, json=slot
            ).status_code
            == 403
        )
        made = admin.post("/api/admin/pickup-slots", headers=headers, json=slot)
        assert made.status_code == 201
        slot_id = made.json()["id"]
        slot_edit = {**slot, "revision": made.json()["revision"], "capacity": 3}
        assert (
            admin.put(
                f"/api/admin/pickup-slots/{slot_id}", headers=headers, json=slot_edit
            ).status_code
            == 200
        )
        assert (
            admin.put(
                f"/api/admin/pickup-slots/{slot_id}", headers=headers, json=slot_edit
            ).status_code
            == 409
        )
        pickup = staff.get(f"/api/admin/pickup-calendar/{stores[0]}/{day}").json()
        assert next(row for row in pickup if row["id"] == slot_id)["capacity"] == 3
        hours = {"revision": 0, "intervals": [[540, 720]]}
        assert (
            staff.put(
                f"/api/admin/workshop/days/{stores[0]}/{day}",
                headers=headers,
                json=hours,
            ).status_code
            == 403
        )
        assert (
            admin.put(
                f"/api/admin/workshop/days/{stores[0]}/{day}",
                headers=headers,
                json=hours,
            ).status_code
            == 200
        )
        assert staff.get(f"/api/admin/workshop-calendar/{stores[0]}/{day}").json()[
            "intervals"
        ] == [[540, 720]]
        edit = {
            **stock,
            "action": "adjust",
            "delta": -1,
            "revision": received.json()["revision"],
            "reason": "Recounted",
        }
        adjusted = staff.post(path, headers=headers, json=edit)
        assert adjusted.status_code == 200 and adjusted.json()["on_hand"] == 2
        assert (
            staff.post(
                path,
                headers=headers,
                json={**edit, "delta": -3, "revision": adjusted.json()["revision"]},
            ).status_code
            == 409
        )
        stock_rev = adjusted.json()["revision"]
        for bad_edit, expected_status, expected_code in (
            ({**edit, "delta": 0, "revision": stock_rev}, 422, "invalid_stock_delta"),
            (
                {**stock, "delta": -1, "revision": stock_rev},
                422,
                "invalid_stock_delta",
            ),
            (
                {**edit, "delta": 2_147_483_647, "revision": stock_rev},
                409,
                "stock_outside_bounds",
            ),
        ):
            refused = staff.post(path, headers=headers, json=bad_edit)
            assert refused.status_code == expected_status, refused.text
            assert refused.json()["detail"] == {"code": expected_code}
        held_sku = f"held-{sku}"
        with Session(database_engine()) as db, db.begin():
            bike = db.scalars(select(Variant).where(Variant.sku == sku)).one()
            held_variant = Variant(
                product_id=bike.product_id,
                bike_id=bike.bike_id,
                sku=held_sku,
                size="L",
                finish="black",
                options={"size": "L", "finish": "black"},
                price_vnd=100_000,
            )
            db.add(held_variant)
            db.flush()
            held_variant_id = held_variant.id
            db.add(
                Inventory(
                    store_id=stores[0],
                    variant_id=held_variant_id,
                    lot="held-lot",
                    on_hand=3,
                    held=2,
                    revision=1,
                )
            )
        for bad_held, expected_code in (
            (
                {
                    "sku": held_sku,
                    "lot": "held-lot",
                    "action": "adjust",
                    "delta": 1,
                    "revision": 0,
                    "reason": "Stale rev 0",
                },
                "stock_changed",
            ),
            (
                {
                    "sku": held_sku,
                    "lot": "held-lot",
                    "action": "adjust",
                    "delta": -2,
                    "revision": 1,
                    "reason": "Below held",
                },
                "stock_outside_bounds",
            ),
        ):
            refused = staff.post(path, headers=headers, json=bad_held)
            assert refused.status_code == 409, refused.text
            assert refused.json()["detail"] == {"code": expected_code}
        with Session(database_engine()) as db:
            held_row = db.get(Inventory, (stores[0], held_variant_id, "held-lot"))
            assert (
                held_row is not None
                and held_row.on_hand == 3
                and held_row.held == 2
                and held_row.revision == 1
            )
            assert (
                db.scalars(
                    select(DeskStockMovement.revision).where(
                        DeskStockMovement.variant_id == held_variant_id
                    )
                ).all()
                == []
            )
        role_path = f"/api/admin/users/{staff_id}/role"
        role = {
            "role": "staff",
            "store_id": stores[1],
            "previous_role": "staff",
            "previous_store_id": stores[0],
            "reason": "Store assignment",
        }
        assert staff.put(role_path, headers=headers, json=role).status_code == 403
        with Session(database_engine()) as db:
            admin_email = admin.get("/api/me").json()["email"]
            admin_id = db.scalar(select(User.id).where(User.email == admin_email))
            assert admin_id is not None
        self_edit = admin.put(
            f"/api/admin/users/{admin_id}/role",
            headers=headers,
            json={
                "role": "customer",
                "store_id": None,
                "previous_role": "admin",
                "previous_store_id": None,
                "reason": "Self demote",
            },
        )
        assert self_edit.status_code == 409
        assert self_edit.json()["detail"] == {"code": "cannot_change_own_role"}
        stale_role = admin.put(
            role_path,
            headers=headers,
            json={**role, "previous_role": "customer", "previous_store_id": None},
        )
        assert stale_role.status_code == 409
        assert stale_role.json()["detail"] == {"code": "role_changed"}
        for bad_role in (
            {**role, "role": "staff", "store_id": None},
            {**role, "role": "admin", "store_id": stores[0]},
        ):
            invalid_role = admin.put(role_path, headers=headers, json=bad_role)
            assert invalid_role.status_code == 422, invalid_role.text
            assert invalid_role.json()["detail"] == {"code": "invalid_staff_store"}
        with Session(database_engine()) as db:
            unchanged = db.get_one(User, staff_id)
            assert (unchanged.role, unchanged.store_id) == ("staff", stores[0])
            assert db.get_one(User, admin_id).role == "admin"
            assert (
                db.scalars(
                    select(DeskRoleChange.id).where(
                        DeskRoleChange.user_id.in_([staff_id, admin_id])
                    )
                ).all()
                == []
            )
        assert admin.put(role_path, headers=headers, json=role).status_code == 200
        assert staff.get(path).status_code == 401
        with TestClient(app, base_url=origin, client=("127.0.0.43", 50000)) as peer:
            staff_login(peer, None)
            peer_email = peer.get("/api/me").json()["email"]
            with Session(database_engine()) as db:
                peer_id = db.scalar(select(User.id).where(User.email == peer_email))
                assert peer_id is not None
            demoted = admin.put(
                f"/api/admin/users/{peer_id}/role",
                headers=headers,
                json={
                    "role": "customer",
                    "store_id": None,
                    "previous_role": "admin",
                    "previous_store_id": None,
                    "reason": "Demote second admin",
                },
            )
            assert demoted.status_code == 200, demoted.text
            assert peer.get(path).status_code == 401
        with Session(database_engine()) as db:
            variant_id = db.scalar(select(Variant.id).where(Variant.sku == sku))
            row = db.get(Inventory, (stores[0], variant_id, "test-lot"))
            assert row is not None and row.on_hand == 2 and row.held == 0
            audits = list(
                db.scalars(
                    select(DeskStockMovement)
                    .where(DeskStockMovement.variant_id == variant_id)
                    .order_by(DeskStockMovement.revision)
                )
            )
            assert [(audit.delta, audit.actor_id) for audit in audits] == [
                (3, staff_id),
                (-1, staff_id),
            ]
            audit_role = db.scalar(
                select(DeskRoleChange).where(DeskRoleChange.user_id == staff_id)
            )
            assert audit_role is not None and audit_role.store_id == stores[1]
    assert audit_actions(mark) >= {"stock.receive", "stock.adjust", "role.change"}


def test_transfer_invites_once_and_reserves_booking_only_after_arrival(
    checkout_data: tuple[TestClient, str, list[int]],
) -> None:
    client, sku, stores = checkout_data
    engine = database_engine()
    body = pay_request(client, sku, 2, pickup_store_id=stores[0])
    response = client.post(
        "/api/orders", headers={**headers, "Idempotency-Key": "pickup"}, json=body
    )
    assert response.status_code == 201, response.text
    order_id = UUID(response.json()["order_id"])
    with Session(engine) as db, db.begin():
        assert (
            decide_capture(db, order_id, f"pickup-{sku}", 13_000_250, "VND") == "sale"
        )
    slot_id = pickup_slot(stores[0])
    path = f"/api/orders/{order_id}"
    detail = client.get(path).json()
    assert len(detail["transfers"]) == 1 and not detail["shipments"]
    assert sum(unit["transfer_id"] is not None for unit in detail["units"]) == 1
    assert detail["appointment"] is None and not detail["can_book"]
    assert detail["pickup_earliest_at"] is None
    booking = {"slot_id": slot_id, "revision": detail["revision"]}
    response = client.post(f"{path}/appointments", headers=headers, json=booking)
    assert response.json()["detail"]["code"] == "pickup_not_ready"
    transfer = detail["transfers"][0]
    action = f"/api/admin/orders/{order_id}/transfers/{transfer['id']}"
    with (
        TestClient(app, base_url=origin) as source,
        TestClient(app, base_url=origin) as destination,
    ):
        staff_login(source, stores[1])
        staff_login(destination, stores[0])
        queue_path = f"/api/admin/pickup-queue/{stores[0]}"

        def steps(client: TestClient, store: int) -> dict[str, int]:
            response = client.get(f"/api/admin/pickup-queue/{store}")
            assert response.status_code == 200, response.text
            return {
                row["step"]: row["quantity"]
                for row in response.json()["items"]
                if row["order_id"] == str(order_id) and row["sku"] == sku
            }

        assert source.get(queue_path).status_code == 404
        assert client.get(queue_path).status_code == 403
        assert steps(source, stores[1]) == {"dispatch": 1}
        assert steps(destination, stores[0]) == {"pick": 1, "waiting_transfer": 1}
        # The queue, the order and the order list give this store the same name.
        listed = destination.get(f"/api/admin/orders?q={order_id}").json()[0]
        detail = destination.get(f"/api/admin/orders/{order_id}").json()
        queued = [
            row["customer_name"]
            for row in destination.get(queue_path).json()["items"]
            if row["order_id"] == str(order_id)
        ]
        assert listed["customer_name"]
        assert {*queued, detail["customer_name"]} == {listed["customer_name"]}
        assert (
            destination.post(f"{action}/dispatch", headers=headers).status_code == 404
        )
        assert (
            source.post(f"{action}/dispatch", headers=headers).json()["status"]
            == "in_transit"
        )
        assert source.post(f"{action}/receive", headers=headers).status_code == 404
        assert steps(source, stores[1]) == {}
        assert steps(destination, stores[0]) == {"pick": 1, "receive": 1}
        assert purposes(order_id) == ["confirm_order"]
        received = destination.post(f"{action}/receive", headers=headers)
        assert received.status_code == 200 and received.json()["status"] == "arrived"
        assert steps(destination, stores[0]) == {"pick": 2}
        assert (
            destination.post(f"{action}/receive", headers=headers).json()
            == received.json()
        )
        [ready] = order_mails(order_id)
        assert ready.purpose == "invite_pickup"
        assert ready.subject == "Hàng trong đơn Tori của bạn đã có tại cửa hàng nhận"
        assert "000123" not in f"{ready.subject}{ready.body}"
        assert purposes(order_id) == []
        after = client.get(path).json()
        assert after["can_book"] and after["appointment"] is None
        booking["revision"] = after["revision"]
        early_id = pickup_slot(stores[0])
        with Session(engine) as db, db.begin():
            early = db.get(PickupSlot, early_id)
            eligible = db.get(PickupSlot, slot_id)
            assert early is not None and eligible is not None
            early.starts_at = database_time(db) + timedelta(hours=1)
            early.ends_at = early.starts_at + timedelta(hours=1)
            cutoff = datetime.fromisoformat(after["pickup_earliest_at"])
            assert early.starts_at < cutoff <= eligible.starts_at
        too_early = client.post(
            f"{path}/appointments",
            headers=headers,
            json={**booking, "slot_id": early_id},
        )
        assert too_early.json()["detail"]["code"] == "slot_unavailable"
        response = client.post(f"{path}/appointments", headers=headers, json=booking)
        assert response.json() == {"slot_id": slot_id, "state": "booked"}
        assert steps(destination, stores[0]) == {}
        with Session(engine) as db, db.begin():
            slot = db.get(PickupSlot, slot_id)
            assert slot is not None
            slot.starts_at = database_time(db) - timedelta(days=1)
            slot.ends_at = slot.starts_at + timedelta(hours=1)
        assert steps(destination, stores[0]) == {"collect": 2}
        assert (
            client.post(f"{path}/appointments", headers=headers, json=booking).json()
            == response.json()
        )
        assert (
            destination.post(
                f"/api/admin/orders/{order_id}/collect", headers=headers
            ).json()["state"]
            == "collected"
        )
        assert steps(destination, stores[0]) == {}
        [moved] = [unit["id"] for unit in detail["units"] if unit["transfer_id"]]
        for desk, allowed in ((source, False), (destination, True)):
            units = desk.get(f"/api/admin/orders/{order_id}").json()["units"]
            shown = {unit["id"]: unit["can_hand_over"] for unit in units}
            assert shown[moved] is allowed
            saved = desk.post(
                f"/api/admin/orders/{order_id}/handover",
                headers=headers,
                json={
                    "bike_unit_id": moved,
                    "unit_id": moved,
                    "kind": "inspection",
                    "previous": 0,
                },
            )
            assert saved.status_code == (201 if allowed else 404), saved.text
    with Session(engine) as db:
        invites = db.scalars(
            select(OutboxJob.operation_key).where(
                OutboxJob.order_id == order_id, OutboxJob.kind == "invite_pickup"
            )
        ).all()
        assert len(invites) == 1
        stocks = db.scalars(
            select(Inventory)
            .join(Variant, Variant.id == Inventory.variant_id)
            .where(Variant.sku == sku)
        ).all()
        assert [(stock.on_hand, stock.held) for stock in stocks] == [(0, 0), (0, 0)]


def test_stock_balances_distinguish_held_zero_low_and_unrecorded(
    checkout_data: tuple[TestClient, str, list[int]], monkeypatch: pytest.MonkeyPatch
) -> None:
    client, sku, stores = checkout_data
    store, other = stores
    path = f"/api/admin/stock-balances/{store}"
    monkeypatch.setenv("TORI_LOW_STOCK_THRESHOLD", "2")
    with (
        TestClient(app, base_url=origin) as staff,
        TestClient(app, base_url=origin) as admin,
    ):
        staff_login(staff, store)
        staff_login(admin, None)

        def balance(level: str) -> dict[str, Any]:
            # The seeded catalogue can push this SKU past the first page.
            for offset in count(0, 50):
                response = staff.get(path, params={"level": level, "offset": offset})
                assert response.status_code == 200, response.text
                assert response.headers["Cache-Control"] == "no-store"
                data = response.json()
                assert data["low_threshold"] == 2
                items: list[dict[str, Any]] = data["items"]
                assert items, f"{sku} is not listed as {level}"
                for item in items:
                    if item["sku"] == sku:
                        return item
            raise AssertionError("unreachable")

        assert client.get(path).status_code == 403
        assert staff.get(f"/api/admin/stock-balances/{other}").status_code == 404
        assert admin.get(f"/api/admin/stock-balances/{other}").status_code == 200
        assert staff.get(path, params={"level": "unknown"}).status_code == 422
        with Session(database_engine()) as db:
            [names] = db.execute(
                select(Variant.options, Product.id)
                .join(Product, Product.id == Variant.product_id)
                .where(Variant.sku == sku)
            )
            named = {
                "name": db.scalar(
                    select(ProductTranslation.name).where(
                        ProductTranslation.product_id == names.id,
                        ProductTranslation.locale == "vi",
                    )
                ),
                "options": names.options,
            }
        assert balance("low") == {"sku": sku, "sellable": 1, "level": "low", **named}
        assert (
            staff.get(path, params={"term": "no-matching-stock-query"}).json()["items"]
            == []
        )
        found = staff.get(path, params={"term": sku.swapcase()}).json()["items"]
        assert [item["sku"] for item in found] == [sku]
        [lot] = staff.get(f"/api/admin/stock/{store}", params={"sku": sku}).json()
        # Goods without a name in this language still count.
        assert lot["name"] == named["name"] and lot["options"] == named["options"]
        monkeypatch.delenv("TORI_LOW_STOCK_THRESHOLD")
        available: list[dict[str, Any]] = []
        for offset in count(0, 50):
            disabled = staff.get(
                path, params={"level": "available", "offset": offset}
            ).json()
            assert disabled["low_threshold"] == 0
            if not disabled["items"]:
                break
            available += disabled["items"]
        assert {
            "sku": sku,
            "sellable": 1,
            "level": "available",
            **named,
        } in available
        monkeypatch.setenv("TORI_LOW_STOCK_THRESHOLD", "2")
        with Session(database_engine()) as db, db.begin():
            variant = db.scalar(select(Variant).where(Variant.sku == sku))
            assert variant is not None
            variant_id = variant.id
            row = db.scalar(
                select(Inventory).where(
                    Inventory.variant_id == variant_id, Inventory.store_id == store
                )
            )
            assert row is not None
            row.held = row.on_hand
            db.add(
                Inventory(
                    store_id=store, variant_id=variant_id, lot="test", on_hand=5, held=3
                )
            )
        assert balance("low")["sellable"] == 2
        with Session(database_engine()) as db, db.begin():
            first = db.get(Inventory, (store, variant_id, "test"))
            assert first is not None
            first.held = first.on_hand
        assert balance("zero")["sellable"] == 0
        with Session(database_engine()) as db, db.begin():
            for row in db.scalars(
                select(Inventory).where(
                    Inventory.variant_id == variant_id, Inventory.store_id == store
                )
            ):
                db.delete(row)
        assert balance("unrecorded")["sellable"] is None


def test_pickup_queue_orders_by_booked_due_time_before_undated_work(
    checkout_data: tuple[TestClient, str, list[int]],
) -> None:
    _, sku, stores = checkout_data
    store = stores[0]
    engine = database_engine()
    with Session(engine) as db, db.begin():
        stock = db.scalar(
            select(Inventory)
            .join(Variant)
            .where(Inventory.store_id == store, Variant.sku == sku)
        )
        assert stock is not None
        stock.on_hand = 4

    def place(slot_id: int) -> str:
        with TestClient(app, base_url=origin, client=(uuid4().hex, 5000)) as buyer:
            body = pay_request(
                buyer, sku, 1, pickup_store_id=store, pickup_slot_id=slot_id
            )
            order = buyer.post(
                "/api/orders",
                headers={**headers, "Idempotency-Key": "queue"},
                json=body,
            )
            assert order.status_code == 201, order.text
            order_id = str(order.json()["order_id"])
        with Session(engine) as db, db.begin():
            assert (
                decide_capture(
                    db, UUID(order_id), f"queue:{order_id}", 6_500_125, "VND"
                )
                == "sale"
            )
        return order_id

    later_slot = pickup_slot(store)
    later_order = place(later_slot)
    earlier_slot = pickup_slot(store)
    earlier_order = place(earlier_slot)
    future_order = place(pickup_slot(store))
    undated_order = place(pickup_slot(store))
    with Session(engine) as db, db.begin():
        released = db.get(Appointment, UUID(undated_order))
        assert released is not None
        released.state = "released"
        today = (
            database_time(db)
            .astimezone(local_time)
            .replace(hour=0, minute=0, second=0, microsecond=0)
        )
        for slot_id, due in (
            (earlier_slot, today - timedelta(hours=1)),
            (later_slot, today + timedelta(hours=8)),
        ):
            slot = db.get(PickupSlot, slot_id)
            assert slot is not None
            slot.starts_at, slot.ends_at = due, due + timedelta(minutes=30)

    with TestClient(app, base_url=origin) as admin:
        staff_login(admin, None)
        response = admin.get(f"/api/admin/pickup-queue/{store}")
        assert response.status_code == 200, response.text
        items = [row for row in response.json()["items"] if row["sku"] == sku]
        assert [(row["order_id"], row["step"]) for row in items] == [
            (earlier_order, "collect"),
            (later_order, "collect"),
            (undated_order, "pick"),
        ]
        assert items[0]["due_at"] < items[1]["due_at"]
        assert items[2]["due_at"] is None
        assert items[0]["state"] == "booked"
        assert items[0]["name"] == sku
        ready = admin.post(f"/api/admin/orders/{earlier_order}/ready", headers=headers)
        assert ready.status_code == 200, ready.text
        items = admin.get(f"/api/admin/pickup-queue/{store}").json()["items"]
        assert (
            next(row["state"] for row in items if row["order_id"] == earlier_order)
            == "ready_to_collect"
        )
        other = admin.get(f"/api/admin/pickup-queue/{stores[1]}").json()
        assert not any(
            row["order_id"] in {earlier_order, later_order, future_order, undated_order}
            for row in other["items"]
        )


def test_local_pickup_booking_races_slot_closure(
    checkout_data: tuple[TestClient, str, list[int]],
) -> None:
    client, sku, stores = checkout_data
    engine = database_engine()
    slot_id = pickup_slot(stores[0])
    body = pay_request(
        client, sku, 1, pickup_store_id=stores[0], pickup_slot_id=slot_id
    )
    with Session(engine) as db:
        slot = db.get(PickupSlot, slot_id)
        assert slot is not None
        edit = {
            "store_id": stores[0],
            "starts_at": slot.starts_at.isoformat(),
            "ends_at": slot.ends_at.isoformat(),
            "capacity": 0,
            "closed": True,
            "revision": slot.revision,
        }
    both = Barrier(2)
    with (
        TestClient(app, base_url=origin) as admin,
        ThreadPoolExecutor(max_workers=2) as pool,
    ):
        staff_login(admin, None)

        def close_slot() -> int:
            both.wait(timeout=5)
            response = admin.put(
                f"/api/admin/pickup-slots/{slot_id}", headers=headers, json=edit
            )
            return int(response.status_code)

        def start_pay() -> tuple[int, str | None]:
            both.wait(timeout=5)
            response = client.post(
                "/api/orders", headers={**headers, "Idempotency-Key": "slot"}, json=body
            )
            return int(response.status_code), response.json().get("order_id")

        payment = pool.submit(start_pay)
        closure = pool.submit(close_slot)
        status, order_id = payment.result(timeout=10)
        assert (status, closure.result(timeout=10)) in ((201, 409), (409, 200))
        if order_id is not None:
            with Session(engine) as db, db.begin():
                assert (
                    decide_capture(db, UUID(order_id), f"local-{sku}", 6_500_125, "VND")
                    == "sale"
                )
            denied = admin.put(
                f"/api/admin/pickup-slots/{slot_id}", headers=headers, json=edit
            )
            assert denied.status_code == 409


@pytest.mark.parametrize("lead_days", [0, 1])
def test_delivery_quote_keeps_promised_date_across_midnight(
    checkout_data: tuple[TestClient, str, list[int]],
    monkeypatch: pytest.MonkeyPatch,
    lead_days: int,
) -> None:
    client, sku, stores = checkout_data
    with Session(database_engine()) as db, db.begin():
        now = (database_time(db).astimezone(local_time) + timedelta(days=1)).replace(
            hour=23, minute=55, second=0, microsecond=0
        )
        db.add(DeliveryLocality(code=sku))
        db.flush()
        db.add(DeliveryCoverage(locality=sku, store_id=stores[0], lead_days=lead_days))
        db.add(ShippingWeightBand(locality=sku, max_weight_grams=5000, fee_vnd=50_000))
    monkeypatch.setattr("tori.checkout.database_time", lambda db: now)
    body = pay_request(
        client, sku, 1, delivery_locality=sku, delivery_address="Example address"
    )
    promised = (now.date() + timedelta(days=lead_days)).isoformat()
    now += timedelta(minutes=6)
    placed = client.post(
        "/api/orders",
        headers={**headers, "Idempotency-Key": "after-midnight"},
        json=body,
    )
    if lead_days == 0:
        assert placed.status_code == 409, placed.text
        assert placed.json()["detail"]["code"] == "quote_changed"
    else:
        assert placed.status_code == 201, placed.text
        order = client.get(f"/api/orders/{placed.json()['order_id']}").json()
        assert order["shipments"][0]["promised_on"] == promised


def test_shipping_calendar_edit_forces_requote(
    checkout_data: tuple[TestClient, str, list[int]],
) -> None:
    mark = audit_mark()
    client, sku, stores = checkout_data
    with Session(database_engine()) as db:
        today = database_time(db).astimezone(local_time).date()
    weekday = (today.weekday() + 3) % 7
    with TestClient(app, base_url=origin) as admin:
        staff_login(admin, None)
        path = f"/api/admin/zones/{sku}/{stores[1]}"
        terms = {
            "lead_days": 1,
            "service_days": [weekday],
            "revision": 0,
            "active": True,
        }
        assert admin.put(
            f"/api/admin/zones/{sku}",
            headers=headers,
            json={
                "name_vi": "Tỉnh thử",
                "name_en": "Test province",
                "revision": 0,
                "active": True,
            },
        ).is_success
        assert admin.put(path, headers=headers, json=terms).json()["revision"] == 1
        band = f"/api/admin/zones/{sku}/weight-bands/5000"
        assert (
            admin.put(
                band, headers=headers, json={"revision": 0, "fee_vnd": 100_000}
            ).status_code
            == 200
        )
        body = pay_request(
            client, sku, 1, delivery_locality=sku, delivery_address="Example address"
        )
        with Session(database_engine()) as db:
            saved = db.get(Quote, UUID(str(body["quote_id"])))
            assert saved is not None
            assert (
                saved.snapshot["quote"]["delivery_routes"][0]["promised_on"]
                == (today + timedelta(days=3)).isoformat()
            )
        changed = admin.put(
            path, headers=headers, json={**terms, "revision": 1, "lead_days": 4}
        )
        assert changed.json()["revision"] == 2
        rejected = client.post(
            "/api/orders",
            headers={**headers, "Idempotency-Key": "zone-change"},
            json=body,
        )
        assert rejected.json()["detail"]["code"] == "quote_changed"
    removed = admin.delete(band, headers=headers, params={"revision": 1})
    assert removed.status_code == 204, removed.text
    assert audit_actions(mark) >= {
        "delivery.coverage",
        "delivery.fee",
        "delivery.fee_remove",
    }


def test_admin_locality_search_coverage_and_retirement(
    checkout_data: tuple[TestClient, str, list[int]],
) -> None:
    buyer, sku, stores = checkout_data
    prefix = f"{sku}-zone"
    path = f"/api/admin/zones/{prefix}"
    listing = f"/api/admin/zones?q={prefix}"
    local = {
        "name_vi": "Tỉnh thử",
        "name_en": "Test province",
        "revision": 0,
        "active": True,
    }
    store_path = f"{path}/{stores[0]}"
    coverage = {"lead_days": 1, "service_days": [0, 3], "revision": 0, "active": True}
    assert buyer.get(listing).status_code == 403
    with (
        TestClient(app, base_url=origin) as admin,
        TestClient(app, base_url=origin) as staff,
    ):
        staff_login(admin, None)
        staff_login(staff, stores[0])
        assert staff.put(path, headers=headers, json=local).status_code == 403
        assert admin.put(path, json=local).status_code == 403
        for unknown in (store_path, f"/api/admin/zones/bad_code/{stores[0]}"):
            missing = admin.put(unknown, headers=headers, json=coverage)
            assert missing.status_code == 404, missing.text
            assert missing.json()["detail"]["code"] == "zone_not_found"
        mark = audit_mark()
        created = admin.put(path, headers=headers, json=local)
        assert created.status_code == 200, created.text
        assert audit_actions(mark) == {"delivery.coverage"}
        mark = audit_mark()
        edit = {**local, "revision": 1}
        edited = admin.put(f"/api/admin/zones/{sku}-audit", headers=headers, json=local)
        assert edited.is_success
        assert admin.put(
            f"/api/admin/zones/{sku}-audit", headers=headers, json=edit
        ).is_success
        with Session(database_engine()) as db:
            events = select(func.count()).select_from(AdminAuditEvent)
            assert db.scalar(events.where(AdminAuditEvent.id > mark)) == 2
        assert created.json() == {
            **local,
            "code": prefix,
            "revision": 1,
            "coverage": [],
        }
        assert admin.put(path, headers=headers, json=local).status_code == 409
        assert admin.put(path + "-second", headers=headers, json=local).is_success
        assert staff.get(f"{listing}&limit=1").json() == {
            "items": [created.json()],
            "has_next": True,
        }
        assert (
            staff.get(f"{listing}&limit=1&offset=1").json()["items"][0]["code"]
            == prefix + "-second"
        )
        assert staff.get("/api/admin/zones", params={"q": "TỈNH THỬ"}).json()["items"]
        assert staff.put(store_path, headers=headers, json=coverage).status_code == 403
        assert (
            admin.put(
                store_path, headers=headers, json={**coverage, "service_days": []}
            ).status_code
            == 422
        )
        route = admin.put(store_path, headers=headers, json=coverage)
        assert route.json()["service_days"] == [0, 3]
        assert admin.put(store_path, headers=headers, json=coverage).status_code == 409
        assert admin.put(
            f"{path}/weight-bands/5000",
            headers=headers,
            json={"revision": 0, "fee_vnd": 0},
        ).is_success
        public = next(
            row for row in buyer.get("/api/zones").json() if row["locality"] == prefix
        )
        assert (public["name_vi"], public["name_en"]) == (
            local["name_vi"],
            local["name_en"],
        )
        body = pay_request(
            buyer, sku, 1, delivery_locality=prefix, delivery_address="Example address"
        )
        current = admin.get(listing).json()["items"][0]
        retired = admin.put(
            path,
            headers=headers,
            json={**local, "revision": current["revision"], "active": False},
        )
        assert retired.json()["coverage"][0]["active"]
        assert [
            item["code"]
            for item in staff.get(f"{listing}&status=inactive").json()["items"]
        ] == [prefix]
        assert all(row["locality"] != prefix for row in buyer.get("/api/zones").json())
        address = {"delivery_address": "Example address"}
        quote = {
            "checkout_id": body["checkout_id"],
            "revision": body["revision"],
            "locale": "vi",
            **address,
        }
        for code in (prefix, f"{prefix}-never-added"):
            unserved = buyer.post(
                "/api/quotes",
                headers=headers,
                json={**quote, "delivery_locality": code},
            )
            assert unserved.status_code == 409, unserved.text
            assert unserved.json()["detail"]["code"] == "delivery_unserved"
        rejected = buyer.post(
            "/api/orders",
            headers={**headers, "Idempotency-Key": "retired-locality"},
            json=body,
        )
        assert (
            rejected.status_code == 409
            and rejected.json()["detail"]["code"] == "delivery_unserved"
        )
        assert admin.put(path, headers=headers, json=local).status_code == 409
        restored = admin.put(
            path,
            headers=headers,
            json={
                **local,
                "name_en": "Renamed province",
                "revision": retired.json()["revision"],
            },
        )
        assert restored.json()["name_en"] == "Renamed province"
        assert any(row["locality"] == prefix for row in buyer.get("/api/zones").json())
        inactive = admin.put(
            store_path,
            headers=headers,
            json={**coverage, "revision": 1, "active": False},
        )
        assert inactive.json()["active"] is False
        assert staff.get(listing).json()["items"][0]["coverage"][0]["active"] is False
        assert all(row["locality"] != prefix for row in buyer.get("/api/zones").json())
        assert admin.put(
            store_path, headers=headers, json={**coverage, "revision": 2}
        ).json()["active"]


def test_admin_weight_boundaries_requote_without_rewriting_order(
    checkout_data: tuple[TestClient, str, list[int]],
) -> None:
    buyer, sku, stores = checkout_data
    public = f"/api/zones/{sku}/weight-bands"
    endpoint = f"/api/admin/zones/{sku}/weight-bands"
    delivery = {"delivery_locality": sku, "delivery_address": "Example address"}
    with (
        TestClient(app, base_url=origin) as admin,
        TestClient(app, base_url=origin) as staff,
    ):
        staff_login(admin, None)
        staff_login(staff, stores[0])
        assert admin.put(
            f"/api/admin/zones/{sku}",
            headers=headers,
            json={
                "name_vi": "Tỉnh thử",
                "name_en": "Test province",
                "revision": 0,
                "active": True,
            },
        ).is_success
        assert admin.put(
            f"/api/admin/zones/{sku}/{stores[0]}",
            headers=headers,
            json={
                "lead_days": 1,
                "service_days": [0, 1, 2, 3, 4, 5, 6],
                "revision": 0,
                "active": True,
            },
        ).is_success
        fee = {"fee_vnd": 70_000, "revision": 0}
        assert (
            staff.put(f"{endpoint}/5000", headers=headers, json=fee).status_code == 403
        )
        assert admin.put(f"{endpoint}/0", headers=headers, json=fee).status_code == 422
        for upper in (5000, 10000, 15000):
            assert (
                admin.put(f"{endpoint}/{upper}", headers=headers, json=fee).status_code
                == 200
            )
        assert (
            admin.put(f"{endpoint}/5000", headers=headers, json=fee).status_code == 409
        )
        stale = pay_request(buyer, sku, 1, **delivery)
        overlap = admin.put(
            f"{endpoint}/10000",
            headers=headers,
            json={**fee, "revision": 1, "new_max_weight_grams": 15000},
        )
        assert (
            overlap.status_code == 409
            and overlap.json()["detail"]["code"] == "weight_band_overlap"
        )
        moved = admin.put(
            f"{endpoint}/10000",
            headers=headers,
            json={**fee, "revision": 1, "new_max_weight_grams": 12000},
        )
        assert moved.json()["max_weight_grams"] == 12000
        assert [band["max_weight_grams"] for band in admin.get(public).json()] == [
            5000,
            12000,
            15000,
        ]
        assert admin.put(
            f"{endpoint}/5000",
            headers=headers,
            json={"revision": 1, "fee_vnd": 80_000},
        ).is_success
        rejected = buyer.post(
            "/api/orders",
            headers={**headers, "Idempotency-Key": "band-change"},
            json=stale,
        )
        assert (
            rejected.status_code == 409
            and rejected.json()["detail"]["code"] == "quote_changed"
        )
        current = pay_request(buyer, sku, 1, **delivery)
        placed = buyer.post(
            "/api/orders",
            headers={**headers, "Idempotency-Key": "place-band"},
            json=current,
        )
        assert placed.status_code == 201, placed.text
        order_id = UUID(placed.json()["order_id"])
        with Session(database_engine()) as db:
            order = db.get(Order, order_id)
            assert order is not None
            snapshot, total, state = order.snapshot, order.total_minor, order.state
            assert snapshot["quote"]["weight_band"]["fee_vnd"] == 80_000
        assert (
            staff.delete(f"{endpoint}/5000?revision=2", headers=headers).status_code
            == 403
        )
        assert (
            admin.delete(f"{endpoint}/5000?revision=1", headers=headers).status_code
            == 409
        )
        assert (
            admin.delete(f"{endpoint}/5000?revision=2", headers=headers).status_code
            == 204
        )
        assert [band["max_weight_grams"] for band in admin.get(public).json()] == [
            12000,
            15000,
        ]
        with Session(database_engine()) as db:
            archived = db.get(ShippingWeightBand, (sku, 5000))
            assert (
                archived is not None and not archived.active and archived.revision == 3
            )
            order = db.get(Order, order_id)
            assert order is not None
            assert (order.snapshot, order.total_minor, order.state) == (
                snapshot,
                total,
                state,
            )
        restored = admin.put(
            f"{endpoint}/5000", headers=headers, json={**fee, "fee_vnd": 50_000}
        )
        assert restored.json()["revision"] == 4
        assert (
            admin.delete(f"{endpoint}/5000?revision=2", headers=headers).status_code
            == 409
        )


def test_downgrade_refuses_to_discard_delivery_area_names() -> None:
    revision = ScriptDirectory.from_config(Config("alembic.ini")).get_revision(
        "f_delivery_admin"
    )
    assert revision is not None
    with (
        database_engine().connect() as connection,
        connection.begin() as transaction,
        Operations.context(MigrationContext.configure(connection)),
    ):
        connection.execute(
            text(
                "INSERT INTO delivery_localities (code, name_vi) "
                "VALUES ('downgrade-guard', 'Tỉnh thử')"
            )
        )
        with (
            pytest.raises(DBAPIError, match="Cannot discard delivery area names"),
            connection.begin_nested(),
        ):
            revision.module.downgrade()
        connection.execute(
            text("UPDATE delivery_localities SET name_vi = NULL, name_en = NULL")
        )
        revision.module.downgrade()
        revision.module.upgrade()
        transaction.rollback()


def set_price(sku: str, price: int) -> None:
    with Session(database_engine()) as db, db.begin():
        variant = db.scalar(select(Variant).where(Variant.sku == sku))
        assert variant is not None
        variant.price_vnd = price
        variant.revision += 1


def add_code(
    sku: str, *, kind: str = "percent", value: int = 10_000, stackable: bool = True
) -> str:
    code = f"D{uuid4().hex[:6]}-{sku[:16]}".upper()
    with Session(database_engine()) as db, db.begin():
        db.add(
            DiscountCode(
                code=code,
                kind=kind,
                value=value,
                active=True,
                stackable=stackable,
                starts_at=database_time(db) - timedelta(days=1),
            )
        )
    return code


def test_discount_rounding_and_stable_unit_ties() -> None:
    now = datetime.now(UTC)
    policy = DiscountPolicy(cap_bps=3000, revision=1)
    code = DiscountCode(
        code="P50",
        kind="percent",
        value=5000,
        active=True,
        stackable=True,
        starts_at=now,
        revision=1,
    )
    rate = ExchangeRate(vnd_per_usd=Decimal(25000))
    terms = DiscountTerms(policy, [code])
    assert discount_total(terms, now, 1_000_005, 1_000_005, None)[0] == 300_001
    assert discount_total(terms, now, 2_501_250, 10_005, rate)[0] == 3_001
    assert discount_total(terms, now, 1, 0, rate)[0] == 0
    assert allocate_discount([(0, 1)], 0) == [(0, 0)]
    assert allocate_discount([(10, 1), (10, 1)], 5) == [(2, 1), (2, 0)]
    policy.cap_bps = 0
    assert discount_total(terms, now, 1_000_005, 1_000_005, None)[0] == 0
    for inactive, starts_at, ends_at in (
        (False, now - timedelta(days=1), None),
        (True, now + timedelta(days=1), None),
        (True, now - timedelta(days=2), now),
    ):
        code.active, code.starts_at, code.ends_at = inactive, starts_at, ends_at
        with pytest.raises(HTTPException) as unavailable:
            discount_total(terms, now, 1_000_005, 1_000_005, None)
        assert unavailable.value.status_code == 409
        unavailable_detail: object = unavailable.value.detail
        assert unavailable_detail == {
            "code": "discount_unavailable",
            "discount_codes": ["P50"],
        }
    for total, currency, line_count, expected in (
        (
            100_000_000,
            "USD",
            1,
            {"code": "charge_above_maximum", "limit": 99_999_999, "currency": "USD"},
        ),
        (
            9_999,
            "VND",
            1,
            {"code": "charge_below_minimum", "limit": 10_000, "currency": "VND"},
        ),
        (10_000, "VND", 101, {"code": "charge_too_many_lines", "limit": 100}),
    ):
        with pytest.raises(HTTPException) as limit_err:
            check_charge(total, currency, line_count)
        assert limit_err.value.status_code == 409
        limit_detail: object = limit_err.value.detail
        assert limit_detail == expected


def test_discount_stack_and_version_revalidated_on_pay(
    checkout_data: tuple[TestClient, str, list[int]],
) -> None:
    mark = audit_mark()
    client, sku, stores = checkout_data
    set_price(sku, 100_000)
    slot = pickup_slot(stores[0])
    first = add_code(sku, value=2000)
    second = add_code(sku, value=1000)
    fixed = add_code(sku, kind="fixed", value=20_000)
    exclusive = add_code(sku, value=1000, stackable=False)
    destination = {"pickup_store_id": stores[0], "pickup_slot_id": slot}
    body = pay_request(
        client, sku, 1, discount_codes=[first.lower(), second], **destination
    )
    with Session(database_engine()) as db:
        quote = db.get(Quote, UUID(str(body["quote_id"])))
        assert quote is not None
        assert quote.snapshot["quote"]["discount_minor"] == 28_000
    request = {
        "checkout_id": body["checkout_id"],
        "revision": body["revision"],
        "locale": "vi",
        **destination,
    }
    for codes, status in [
        ([first, first.lower()], 422),
        ([first, second, fixed, exclusive], 422),
        ([first, exclusive], 409),
    ]:
        assert (
            client.post(
                "/api/quotes",
                headers=headers,
                json={**request, "discount_codes": codes},
            ).status_code
            == status
        )
    expired_code = add_code(sku, value=1000)
    inactive_code = add_code(sku, value=1000)
    unknown_code = f"UNKNOWN-{sku[:12].upper()}"
    with Session(database_engine()) as db, db.begin():
        expired_row = db.get_one(DiscountCode, expired_code)
        expired_row.ends_at = database_time(db) - timedelta(seconds=1)
        expired_row.starts_at = expired_row.ends_at - timedelta(days=1)
        db.get_one(DiscountCode, inactive_code).active = False
        quotes_before = db.scalar(select(func.count()).select_from(Quote))
    for bad_code in (expired_code, inactive_code, unknown_code):
        rejected = client.post(
            "/api/quotes",
            headers=headers,
            json={**request, "discount_codes": [bad_code, first]},
        )
        assert rejected.status_code == 409, rejected.text
        assert rejected.json()["detail"] == {
            "code": "discount_unavailable",
            "discount_codes": [bad_code],
        }
    with Session(database_engine()) as db:
        assert db.scalar(select(func.count()).select_from(Quote)) == quotes_before
    capped = client.post(
        "/api/quotes",
        headers=headers,
        json={**request, "discount_codes": [fixed, second, first]},
    )
    assert capped.status_code == 201, capped.text
    assert capped.json()["discount_minor"] == 30_000
    assert [row["kind"] for row in capped.json()["discounts"]] == [
        "percent",
        "percent",
        "fixed",
    ]
    with TestClient(app, base_url=origin) as admin:
        staff_login(admin, None)
        with Session(database_engine()) as db:
            row = db.get(DiscountCode, first)
            assert row is not None
            edit = {
                "kind": row.kind,
                "value": 2100,
                "revision": row.revision,
                "stackable": True,
                "active": True,
                "starts_at": row.starts_at.isoformat(),
            }
        assert (
            admin.put(
                f"/api/admin/discount-codes/{first}", headers=headers, json=edit
            ).status_code
            == 200
        )
    stale = client.post(
        "/api/orders",
        headers={**headers, "Idempotency-Key": "stale-discount"},
        json=body,
    )
    assert (
        stale.status_code == 409 and stale.json()["detail"]["code"] == "quote_changed"
    )
    with Session(database_engine()) as db:
        policy = db.get(DiscountPolicy, 1)
        assert policy is not None
        cap = {"revision": policy.revision, "cap_bps": policy.cap_bps}
    changed = admin.put("/api/admin/discount-policy", headers=headers, json=cap)
    assert changed.status_code == 200, changed.text
    assert audit_actions(mark) >= {"discount.code", "discount.policy"}


@pytest.fixture
def full_cap(checkout_data: tuple[TestClient, str, list[int]]) -> Iterator[None]:
    engine = database_engine()
    with Session(engine) as db, db.begin():
        policy = db.get(DiscountPolicy, 1, with_for_update=True)
        assert policy is not None
        old_cap = policy.cap_bps
        policy.cap_bps = 10_000
        policy.revision += 1
    try:
        yield
    finally:
        with Session(engine) as db, db.begin():
            policy = db.get(DiscountPolicy, 1, with_for_update=True)
            assert policy is not None
            policy.cap_bps = old_cap
            policy.revision += 1


def test_zero_total_race_and_idempotent_pay_without_session(
    checkout_data: tuple[TestClient, str, list[int]],
    full_cap: None,
) -> None:
    first, sku, stores = checkout_data
    code = add_code(sku)
    engine = database_engine()
    both = Barrier(2)
    pay_headers = {**headers, "Idempotency-Key": "free"}

    def buy(
        client: TestClient, body: dict[str, str | int]
    ) -> tuple[int, dict[str, str]]:
        both.wait(timeout=5)
        response = client.post("/api/orders", headers=pay_headers, json=body)
        payload: dict[str, str] = response.json()
        return int(response.status_code), payload

    with (
        TestClient(app, base_url=origin) as second,
        ThreadPoolExecutor(max_workers=2) as pool,
    ):
        buyers = [
            (
                client,
                pay_request(
                    client, sku, 2, discount_codes=[code], pickup_store_id=stores[0]
                ),
            )
            for client in (first, second)
        ]
        pending = [pool.submit(buy, client, body) for client, body in buyers]
        outcomes = [result.result(timeout=10) for result in pending]
        assert sorted(status for status, _ in outcomes) == [201, 409]
        index = next(
            index for index, (status, _) in enumerate(outcomes) if status == 201
        )
        buyer, body = buyers[index]
        paid = outcomes[index][1]
        assert paid["state"] == "kept"
        assert (
            buyer.post("/api/orders", headers=pay_headers, json=body).json()["order_id"]
            == paid["order_id"]
        )
        detail = buyer.get(f"/api/orders/{paid['order_id']}").json()
        assert detail["total_minor"] == 0 and detail["discount_minor"] == 13_000_250
        assert [unit["net_minor"] for unit in detail["units"]] == [0, 0]
        assert [row["status"] for row in detail["transfers"]] == ["allocated"]
    oid = UUID(paid["order_id"])
    with Session(engine) as db:
        payment = db.get(Payment, oid)
        assert payment is not None and payment.state == "no_charge"
        assert db.scalars(
            select(OutboxJob.kind).where(
                OutboxJob.order_id == oid,
                ~OutboxJob.kind.startswith("push_"),
            )
        ).all() == ["confirm_order"]
        assert db.scalars(select(Hold.state).where(Hold.order_id == oid)).all() == [
            "consumed",
            "consumed",
        ]


@pytest.mark.parametrize("signed_in", [False, True], ids=["guest", "customer"])
def test_repeat_purchase_after_lost_pay_response(
    checkout_data: tuple[TestClient, str, list[int]],
    full_cap: None,
    signed_in: bool,
) -> None:
    client, sku, stores = checkout_data
    second_sku = f"second-{sku}"
    email = f"{sku}@example.test"
    with Session(database_engine()) as db, db.begin():
        if signed_in:
            db.add(User(email=email, password_hash=passwords.hash("local-test")))
        product = Product(
            slug=second_sku, category="city", kind="accessory", lifecycle="active"
        )
        db.add(product)
        db.flush()
        variant = Variant(
            product_id=product.id, sku=second_sku, options={}, price_vnd=100_000
        )
        db.add(variant)
        db.flush()
        db.add(Inventory(store_id=stores[0], variant_id=variant.id, on_hand=1))
    if signed_in:
        login = client.post(
            "/api/auth/login",
            headers=headers,
            json={"email": email, "password": "local-test"},
        )
        assert login.status_code == 200, login.text

    code = add_code(sku)
    first = pay_request(
        client, sku, 2, discount_codes=[code], pickup_store_id=stores[0]
    )
    lookup = f"/api/checkout/{first['checkout_id']}/order"
    untouched = client.get(lookup)
    assert untouched.status_code == 200, untouched.text
    assert untouched.json() is None
    first_headers = {**headers, "Idempotency-Key": "first-purchase"}
    assert (
        client.post("/api/orders", headers=first_headers, json=first).status_code == 201
    )
    with Session(database_engine()) as db:
        first_order_id = db.scalar(
            select(Order.id).where(Order.checkout_id == UUID(str(first["checkout_id"])))
        )
        assert first_order_id is not None

    cart = client.get("/api/cart").json()
    recovered = client.get(lookup)
    assert recovered.status_code == 200, recovered.text
    assert recovered.headers["cache-control"] == "no-store"
    assert recovered.json() == {"id": str(first_order_id), "state": "kept"}
    replay = client.post("/api/orders", headers=first_headers, json=first)
    assert replay.status_code == 201, replay.text
    assert replay.json()["order_id"] == str(first_order_id)
    assert replay.json()["state"] == "kept"
    assert cart["checkout_id"] != first["checkout_id"]
    assert cart["lines"] == []
    second = pay_request(
        client,
        second_sku,
        1,
        discount_codes=[code],
        pickup_store_id=stores[0],
        pickup_slot_id=pickup_slot(stores[0]),
    )
    assert second["checkout_id"] != first["checkout_id"]
    if not signed_in:
        revision = ScriptDirectory.from_config(Config("alembic.ini")).get_revision(
            "0024"
        )
        assert revision is not None
        with (
            database_engine().begin() as connection,
            Operations.context(MigrationContext.configure(connection)),
            pytest.raises(RuntimeError, match="guest checkout history"),
        ):
            revision.module.downgrade()
    assert second["revision"] == first["revision"]
    stale_delete = client.delete(
        f"/api/cart/lines/{sku}",
        headers=headers,
        params={"checkout_id": first["checkout_id"], "revision": first["revision"]},
    )
    assert stale_delete.status_code == 409, stale_delete.text
    assert stale_delete.json()["detail"]["code"] == "cart_changed"
    altered = client.post(
        "/api/orders", headers=first_headers, json={**first, "name": "Other"}
    )
    assert (
        altered.status_code == 409
        and altered.json()["detail"]["code"] == "idempotency_conflict"
    )
    fresh_key = client.post(
        "/api/orders",
        headers={**headers, "Idempotency-Key": "old-cart-new-key"},
        json=first,
    )
    assert (
        fresh_key.status_code == 409
        and fresh_key.json()["detail"]["code"] == "checkout_kept"
    )
    with TestClient(app, base_url=origin) as stranger:
        start_guest(stranger)
        refused = stranger.get(lookup)
        assert refused.status_code == 404, refused.text
        assert refused.json()["detail"] == {"code": "checkout_not_found"}
        assert (
            stranger.post("/api/orders", headers=first_headers, json=first).status_code
            == 404
        )
    paid = client.post(
        "/api/orders",
        headers={**headers, "Idempotency-Key": "second-purchase"},
        json=second,
    )
    assert paid.status_code == 201, paid.text
    assert paid.json()["state"] == "kept"
    assert paid.json()["order_id"] != str(first_order_id)
    for order_id, bought_sku in [
        (str(first_order_id), sku),
        (paid.json()["order_id"], second_sku),
    ]:
        receipt = client.get(f"/api/orders/{order_id}")
        assert receipt.status_code == 200, receipt.text
        assert {line["sku"] for line in receipt.json()["lines"]} == {bought_sku}
    with Session(database_engine()) as db:
        old = db.get(Checkout, UUID(str(first["checkout_id"])))
        assert old is not None and not old.is_current
        old_cart = db.get(Cart, old.id)
        assert old_cart is not None and old_cart.revision == first["revision"]


def test_guest_recovery_and_explicit_claim(
    checkout_data: tuple[TestClient, str, list[int]],
    full_cap: None,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    buyer, sku, stores = checkout_data
    monkeypatch.setenv("TORI_PRODUCT_PHOTO_DIR", str(tmp_path))
    with Session(database_engine()) as db, db.begin():
        product_id = db.scalar(select(Product.id).where(Product.slug == sku))
        assert product_id is not None
        pinned = ProductPhoto(
            product_id=product_id, position=0, alt_vi="Ảnh", alt_en="Photo"
        )
        db.add(pinned)
        db.flush()
        pinned_id = pinned.id
    (tmp_path / f"{pinned_id}.jpg").write_bytes(b"fixture")
    photo = f"/api/catalogue/photos/{pinned_id}"
    data = pay_request(
        buyer, sku, 2, discount_codes=[add_code(sku)], pickup_store_id=stores[0]
    )
    email = f"{uuid4().hex}@example.test"
    data["email"] = email
    response = buyer.post(
        "/api/orders", headers={**headers, "Idempotency-Key": "claimable"}, json=data
    )
    assert response.status_code == 201 and response.json()["state"] == "kept", (
        response.text
    )
    order_id = response.json()["order_id"]
    order_path = f"/api/orders/{order_id}"
    request = {"email": email, "order_id": order_id}
    engine = database_engine()
    other_email = f"{uuid4().hex}@example.test"
    password = "sample password for test"
    with Session(engine) as db, db.begin():
        db.add_all(
            User(email=address, password_hash=passwords.hash(password))
            for address in (email, other_email)
        )

    def delivered_token(purpose: str) -> dict[str, str]:
        mail = FakeMailtrap()
        while deliver_mail(engine, mail):
            pass
        (message,) = [
            message
            for message in mail.messages
            if message.recipient == email and message.purpose == purpose
        ]
        if purpose == "access":
            assert any(
                item.link == f"{origin}/orders/{order_id}"
                and item.purpose == "confirm_order"
                and item.recipient == email
                for item in mail.messages
            )
        return {"token": parse_qs(urlsplit(message.link).fragment)["token"][0]}

    with (
        TestClient(app, base_url=origin, client=("guest-claim-browser", 5000)) as guest,
        TestClient(app, base_url=origin, client=("claim-owner-browser", 5000)) as owner,
        TestClient(
            app, base_url=origin, client=("wrong-claim-browser", 5000)
        ) as stranger,
    ):
        assert buyer.get(order_path).status_code == 200
        assert guest.get(order_path).status_code == 401
        assert (
            guest.post(
                "/api/order-access",
                headers=headers,
                json={**request, "email": other_email},
            ).status_code
            == 202
        )
        assert (
            guest.post("/api/order-access", headers=headers, json=request).status_code
            == 202
        )
        access = delivered_token("access")
        assert guest.get("/api/order-access/redeem").status_code == 405
        redeemed = guest.post("/api/order-access/redeem", headers=headers, json=access)
        assert redeemed.json() == {"order_id": order_id}
        assert (
            "HttpOnly" in redeemed.headers["set-cookie"]
            and "Secure" in redeemed.headers["set-cookie"]
        )
        assert guest.get(order_path).status_code == 200
        # A retired photo and a draft product's photo stay visible to the order's
        # own guest browser and order link, and to nobody else.
        for retired, lifecycle in ((True, "active"), (False, "draft")):
            with Session(engine) as db, db.begin():
                row = db.get(ProductPhoto, pinned_id)
                product = db.get(Product, product_id)
                assert row is not None and product is not None
                row.retired, product.lifecycle = retired, lifecycle
            assert buyer.get(photo).status_code == 200
            assert guest.get(photo).status_code == 200
            assert stranger.get(photo).status_code == 404
        with Session(engine) as db, db.begin():
            product = db.get(Product, product_id)
            assert product is not None
            product.lifecycle = "active"
        support = "/api/support/threads"
        first = {"client_id": str(uuid4()), "body": "Help", "order_id": order_id}
        assert (
            guest.post(
                support, headers=headers, json={**first, "order_id": str(uuid4())}
            ).status_code
            == 403
        )
        tid = guest.post(support, headers=headers, json=first).json()["id"]
        chat = f"{support}/{tid}"
        assert guest.get(chat + "/messages").status_code == 200
        assert buyer.get(chat + "/messages").status_code == 401
        with TestClient(app, base_url=origin, client=(uuid4().hex, 5000)) as operator:
            staff_login(operator, stores[1])
            desk_path = f"/api/admin/orders/{order_id}"
            before = operator.get(desk_path)
            assert before.status_code == 200
            assert len(before.json()["units"]) == 1
            assert operator.post(chat + "/claim", headers=headers).status_code == 200
            assert operator.get(order_path).status_code in (401, 404)
            assert operator.get(desk_path).json() == before.json()
        assert (
            guest.post(
                "/api/order-access/redeem", headers=headers, json=access
            ).status_code
            == 400
        )
        assert guest.get(f"/api/orders/{uuid4()}").status_code == 404
        revoke_token = secrets.token_urlsafe(32)
        with Session(engine) as db, db.begin():
            db.add(
                OrderAccessGrant(
                    token_hash=token_hash(revoke_token),
                    order_id=UUID(order_id),
                    expires_at=database_time(db) + timedelta(hours=2),
                )
            )
        with TestClient(
            app,
            base_url=origin,
            client=("revoke-browser", 5000),
        ) as revoking:
            # With its domain, as a browser stores it, so that the answer can remove it.
            revoking.cookies.set(grant_cookie, revoke_token, domain="tori.test")
            assert revoking.get(order_path).status_code == 200
            assert revoking.get(f"{order_path}/session").status_code == 200
            assert revoking.get(support).status_code == 200
            deleted = revoking.delete("/api/order-access", headers=headers)
            assert deleted.status_code == 204
            assert revoking.cookies.get(grant_cookie) is None
            assert "max-age=0" in deleted.headers["set-cookie"].lower()
            with Session(engine) as db:
                assert db.get(OrderAccessGrant, token_hash(revoke_token)) is None
            replayed_cookie = {"Cookie": f"{grant_cookie}={revoke_token}"}
            # An order answers a dead link like an order of someone else.
            for target, status in (
                (order_path, 404),
                (f"{order_path}/session", 404),
                (support, 401),
            ):
                replayed = revoking.get(target, headers=replayed_cookie)
                assert replayed.status_code == status, target
        assert (
            owner.post(
                "/api/auth/login",
                headers=headers,
                json={"email": email, "password": password},
            ).status_code
            == 200
        )
        assert (
            stranger.post(
                "/api/auth/login",
                headers=headers,
                json={"email": other_email, "password": password},
            ).status_code
            == 200
        )
        assert owner.get(order_path).status_code == 404
        assert owner.get("/api/me/orders").json() == []
        assert (
            owner.post("/api/order-claims", headers=headers, json=access).status_code
            == 400
        )
        assert (
            owner.post(
                "/api/order-claims/request", headers=headers, json=request
            ).status_code
            == 202
        )
        proof = delivered_token("claim")
        assert (
            stranger.post("/api/order-claims", headers=headers, json=proof).status_code
            == 400
        )
        with Session(engine) as db, db.begin():
            sent = db.get_one(Order, UUID(order_id))
            fault = ReturnPhoto(
                order_id=sent.id,
                owner_id=sent.principal,
                created_at=database_time(db),
            )
            db.add(fault)
            db.flush()
            fault_id = fault.id
        with (
            ThreadPoolExecutor(max_workers=1) as pool,
            Session(engine) as db,
            Session(engine) as watch,
        ):
            account = db.scalars(select(User.id).where(User.email == email)).one()
            lock_photo_limit(db, account)
            claiming = pool.submit(
                owner.post, "/api/order-claims", headers=headers, json=proof
            )
            waiting = text(
                """SELECT EXISTS (SELECT FROM pg_locks WHERE locktype = 'advisory'
                AND classid = 15024 AND NOT granted)"""
            )
            # An upload that is being counted for this account goes first.
            while not watch.scalar(waiting):
                assert not claiming.done()
                time.sleep(0.05)
            db.rollback()
            assert claiming.result(timeout=30).json() == {"order_id": order_id}
        # Photos the guest sent count towards the limit of the account.
        with Session(engine) as db:
            moved = db.get_one(OrderClaim, UUID(order_id)).user_id
            assert db.get_one(ReturnPhoto, fault_id).owner_id == moved
        assert (
            owner.post("/api/order-claims", headers=headers, json=proof).status_code
            == 400
        )
        assert owner.get(order_path).status_code == 200
        assert owner.get("/api/me/orders").json()[0]["order_id"] == order_id
        assert stranger.get(order_path).status_code == 404
        assert guest.get(order_path).status_code == 404
        assert guest.get(chat + "/messages").status_code == 401
        assert (
            guest.post(
                chat + "/messages",
                headers=headers,
                json={"client_id": str(uuid4()), "body": "Hi"},
            ).status_code
            == 401
        )
        assert guest.post(chat + "/close", headers=headers).status_code == 401
        assert buyer.get(order_path).status_code == 404


def test_sign_out_ends_guest_rights_and_new_link_ends_old_grants(
    checkout_data: tuple[TestClient, str, list[int]], full_cap: None
) -> None:
    buyer, sku, stores = checkout_data
    data = pay_request(
        buyer,
        sku,
        1,
        discount_codes=[add_code(sku)],
        pickup_store_id=stores[0],
        pickup_slot_id=pickup_slot(stores[0]),
    )
    email = f"{uuid4().hex}@example.test"
    data["email"] = email
    placed = buyer.post(
        "/api/orders", headers={**headers, "Idempotency-Key": "shared"}, json=data
    )
    assert placed.status_code == 201, placed.text
    order_id = placed.json()["order_id"]
    order_path = f"/api/orders/{order_id}"
    engine = database_engine()

    def mailed_link(client: TestClient) -> dict[str, str]:
        with Session(engine) as db, db.begin():
            # The limit of mails per inbox is not under test here.
            db.execute(delete(LoginLimit).where(LoginLimit.client.like("access:%")))
        request = {"email": email, "order_id": order_id}
        sent = client.post("/api/order-access", headers=headers, json=request)
        assert sent.status_code == 202
        mail = FakeMailtrap()
        while deliver_mail(engine, mail):
            pass
        (link,) = [item.link for item in mail.messages if item.purpose == "access"]
        return {"token": parse_qs(urlsplit(link).fragment)["token"][0]}

    def redeem_link(client: TestClient) -> None:
        redeemed = client.post(
            "/api/order-access/redeem", headers=headers, json=mailed_link(client)
        )
        assert redeemed.json() == {"order_id": order_id}

    redeem_link(buyer)
    opened = buyer.post(
        "/api/support/threads",
        headers=headers,
        json={"client_id": str(uuid4()), "body": "Hello", "order_id": order_id},
    )
    assert opened.status_code == 200, opened.text
    chat = f"/api/support/threads/{opened.json()['id']}/messages"
    assert buyer.get(chat).status_code == 200
    guest = buyer.cookies.get(guest_cookie)
    grant = buyer.cookies.get(grant_cookie)
    assert guest and grant
    member = f"{uuid4().hex}@example.test"
    with Session(engine) as db, db.begin():
        db.add(User(email=member, password_hash=passwords.hash("member password")))
    signed_in = buyer.post(
        "/api/auth/login",
        headers=headers,
        json={"email": member, "password": "member password"},
    )
    assert signed_in.status_code == 200
    # Signed in, the browser still holds the guest's order as well.
    assert buyer.get(order_path).status_code == 200
    signed_out = buyer.post("/api/logout", headers=headers)
    assert signed_out.status_code == 204
    cleared = ",".join(signed_out.headers.get_list("set-cookie")).lower()
    for name in (session_cookie, guest_cookie, grant_cookie):
        assert f"{name.lower()}=" in cleared
    assert buyer.cookies.get(guest_cookie) is None
    assert buyer.cookies.get(grant_cookie) is None
    assert buyer.get(order_path).status_code in (401, 404)
    assert buyer.get(chat).status_code == 401
    with TestClient(app, base_url=origin, client=(uuid4().hex, 5000)) as replay:
        for name, value in ((guest_cookie, guest), (grant_cookie, grant)):
            stale = replay.get(order_path, headers={"Cookie": f"{name}={value}"})
            assert stale.status_code in (401, 404), name
            stale = replay.get(chat, headers={"Cookie": f"{name}={value}"})
            assert stale.status_code == 401, name
    with (
        TestClient(app, base_url=origin, client=(uuid4().hex, 5000)) as first,
        TestClient(app, base_url=origin, client=(uuid4().hex, 5000)) as second,
    ):
        # The guest row survived, so a new mailed link still opens the order.
        redeem_link(first)
        assert first.get(order_path).status_code == 200
        assert first.get(chat).status_code == 200
        unused = mailed_link(first)
        # A newer link ends the older one, wherever it was opened.
        redeem_link(second)
        assert second.get(order_path).status_code == 200
        assert first.get(order_path).status_code == 404
        # An older link nobody opened ends too, and the newer access stays.
        late = first.post("/api/order-access/redeem", headers=headers, json=unused)
        assert late.status_code == 400
        assert late.json()["detail"]["code"] == "invalid_mail_proof"
        assert second.get(order_path).status_code == 200


@pytest.mark.parametrize("session", ["live", "expired", "unknown", "none"])
def test_guest_access_ends_with_the_signed_in_time(
    checkout_data: tuple[TestClient, str, list[int]], session: str
) -> None:
    buyer, _, _ = checkout_data
    emails = [f"{uuid4().hex}@example.test" for _ in range(2)]
    engine = database_engine()
    start_guest(buyer)
    token = buyer.cookies.get(guest_cookie)
    assert token
    row = select(GuestSession).where(GuestSession.token_hash == token_hash(token))
    with Session(engine) as db, db.begin():
        for email in emails:
            db.add(User(email=email, password_hash=passwords.hash("member password")))
        # As a booked assessment does.
        db.scalars(row).one().expires_at += timedelta(days=60)

    def sign_in(email: str) -> None:
        answer = buyer.post(
            "/api/auth/login",
            headers=headers,
            json={"email": email, "password": "member password"},
        )
        assert answer.status_code == 200, answer.text

    def its_sessions() -> ColumnElement[bool]:
        user = select(User.id).where(User.email == emails[0]).scalar_subquery()
        return LoginSession.user_id == user

    if session != "none":
        sign_in(emails[0])
        with Session(engine) as db, db.begin():
            until = db.scalars(select(LoginSession.expires_at).where(its_sessions()))
            assert db.scalars(row).one().expires_at == until.one()
            if session == "expired":
                past = database_time(db) - timedelta(minutes=1)
                db.execute(
                    update(LoginSession).where(its_sessions()).values(expires_at=past)
                )
            elif session == "unknown":
                db.execute(delete(LoginSession).where(its_sessions()))
    sign_in(emails[1])
    with Session(engine) as db:
        kept = db.scalars(row).one_or_none()
        assert (kept is not None) == (session in ("live", "none"))


def guest_order_by_mail(
    client: TestClient, sku: str, store_id: int
) -> tuple[str, Callable[[], None]]:
    """A guest's order, and a call that opens a new mailed link to it."""
    data = pay_request(
        client,
        sku,
        1,
        discount_codes=[add_code(sku)],
        pickup_store_id=store_id,
        pickup_slot_id=pickup_slot(store_id),
    )
    email = f"{uuid4().hex}@example.test"
    data["email"] = email
    placed = client.post(
        "/api/orders", headers={**headers, "Idempotency-Key": uuid4().hex}, json=data
    )
    assert placed.status_code == 201, placed.text
    order_id = placed.json()["order_id"]

    def open_link() -> None:
        with Session(database_engine()) as db, db.begin():
            # The limit of mails per inbox is not under test here.
            db.execute(delete(LoginLimit).where(LoginLimit.client.like("access:%")))
        request = {"email": email, "order_id": order_id}
        sent = client.post("/api/order-access", headers=headers, json=request)
        assert sent.status_code == 202
        mail = FakeMailtrap()
        while deliver_mail(database_engine(), mail):
            pass
        (link,) = [
            item.link
            for item in mail.messages
            if item.purpose == "access" and item.recipient == email
        ]
        token = parse_qs(urlsplit(link).fragment)["token"][0]
        opened = client.post(
            "/api/order-access/redeem", headers=headers, json={"token": token}
        )
        assert opened.json() == {"order_id": order_id}

    return f"/api/orders/{order_id}", open_link


def test_sign_up_mails_to_an_inbox_leave_its_order_link(
    checkout_data: tuple[TestClient, str, list[int]], full_cap: None
) -> None:
    buyer, sku, stores = checkout_data
    path, _ = guest_order_by_mail(buyer, sku, stores[0])
    order_id = path.rsplit("/", 1)[1]
    with Session(database_engine()) as db:
        email = db.get_one(Order, UUID(order_id)).snapshot["contact"]["email"]
    with TestClient(app, base_url=origin, client=(f"other-{sku}", 5000)) as other:
        for _ in range(mails_per_recipient + 1):
            other.post("/api/auth/email/signup", headers=headers, json={"email": email})
    answers = []
    # Asking for an order that is not there spends nothing and looks the same.
    for asked in [str(uuid4())] * mails_per_recipient + [order_id]:
        request = {"email": email, "order_id": asked}
        answer = buyer.post("/api/order-access", headers=headers, json=request)
        answers.append((answer.status_code, answer.content))
    assert set(answers) == {(202, b"")}
    with Session(database_engine()) as db:
        sent = db.scalars(
            select(MailProof.order_id).where(
                MailProof.email == email, MailProof.purpose == "access"
            )
        )
        assert sent.all() == [UUID(order_id)]


def member_login() -> dict[str, str]:
    email = f"{uuid4().hex}@example.test"
    with Session(database_engine()) as db, db.begin():
        db.add(User(email=email, password_hash=passwords.hash("member password")))
    return {"email": email, "password": "member password"}


def end_sessions(email: str) -> None:
    """As ending them from another device does."""
    with Session(database_engine()) as db, db.begin():
        user = select(User.id).where(User.email == email).scalar_subquery()
        db.execute(delete(LoginSession).where(LoginSession.user_id == user))


def test_a_link_opened_after_the_session_ended_outlives_the_next_sign_in(
    checkout_data: tuple[TestClient, str, list[int]], full_cap: None
) -> None:
    buyer, sku, stores = checkout_data
    order_path, open_link = guest_order_by_mail(buyer, sku, stores[0])
    member = member_login()

    def sign_in() -> None:
        answer = buyer.post("/api/auth/login", headers=headers, json=member)
        assert answer.status_code == 200, answer.text

    open_link()
    guest = buyer.cookies.get(guest_cookie)
    sign_in()
    end_sessions(member["email"])
    assert buyer.get(order_path).status_code == 401
    open_link()
    assert buyer.get(order_path).status_code == 200
    # What the browser held before the end is over; only the new link counts.
    with TestClient(app, base_url=origin, client=(uuid4().hex, 5000)) as replay:
        stale = replay.get(order_path, headers={"Cookie": f"{guest_cookie}={guest}"})
        assert stale.status_code in (401, 404)
    sign_in()
    assert buyer.get(order_path).status_code == 200
    # A link opened before the end still ends with it.
    end_sessions(member["email"])
    sign_in()
    assert buyer.get(order_path).status_code == 404


@pytest.mark.parametrize("replaced", [False, True])
def test_a_link_opened_near_the_end_of_a_sign_in_ends_with_it(
    checkout_data: tuple[TestClient, str, list[int]], full_cap: None, replaced: bool
) -> None:
    buyer, sku, stores = checkout_data
    order_path, open_link = guest_order_by_mail(buyer, sku, stores[0])
    order_id = UUID(order_path.rpartition("/")[2])
    grant = select(OrderAccessGrant).where(OrderAccessGrant.order_id == order_id)
    member = member_login()
    login = "/api/auth/login"
    assert buyer.post(login, headers=headers, json=member).is_success
    if replaced:
        # A sign-in was sent again, and this browser never got the answer.
        held = "; ".join(f"{name}={value}" for name, value in buyer.cookies.items())
        with TestClient(app, base_url=origin, client=(uuid4().hex, 5000)) as lost:
            sent = lost.post(login, headers={**headers, "Cookie": held}, json=member)
            assert sent.is_success
    user = select(User.id).where(User.email == member["email"]).scalar_subquery()
    with Session(database_engine()) as db, db.begin():
        ends = database_time(db) + timedelta(minutes=10)
        db.execute(
            update(LoginSession)
            .where(LoginSession.user_id == user)
            .values(expires_at=ends)
        )
    open_link()
    with Session(database_engine()) as db:
        assert db.scalars(grant).one().expires_at == ends
    # An earlier session leaves the usual time to a link opened after it.
    assert buyer.post("/api/logout", headers=headers).status_code == 204
    open_link()
    with Session(database_engine()) as db:
        assert db.scalars(grant).one().expires_at > ends + timedelta(minutes=60)
    assert buyer.get(order_path).status_code == 200


@pytest.mark.parametrize("newer", ["live", "ended"])
def test_a_repeated_sign_in_keeps_the_guest_order(
    checkout_data: tuple[TestClient, str, list[int]], full_cap: None, newer: str
) -> None:
    buyer, sku, stores = checkout_data
    order_path, _ = guest_order_by_mail(buyer, sku, stores[0])
    member = member_login()
    login = "/api/auth/login"
    assert buyer.post(login, headers=headers, json=member).is_success
    held = "; ".join(f"{name}={value}" for name, value in buyer.cookies.items())
    with TestClient(app, base_url=origin, client=(uuid4().hex, 5000)) as lost:
        # The server answers twice, and the buyer's browser gets neither answer.
        for _ in range(2):
            sent = lost.post(login, headers={**headers, "Cookie": held}, json=member)
            assert sent.is_success
            lost.cookies.clear()
    assert buyer.get(order_path).status_code == 401
    if newer == "ended":
        end_sessions(member["email"])
    assert buyer.post(login, headers=headers, json=member).is_success
    kept = buyer.get(order_path).status_code
    assert kept == (200 if newer == "live" else 404)


def test_photos_of_a_guest_order_end_with_the_session(
    checkout_data: tuple[TestClient, str, list[int]],
    full_cap: None,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    buyer, sku, stores = checkout_data
    monkeypatch.setenv("TORI_PRODUCT_PHOTO_DIR", str(tmp_path))
    with Session(database_engine()) as db, db.begin():
        product_id = db.scalars(select(Product.id).where(Product.slug == sku)).one()
        shown = ProductPhoto(
            product_id=product_id, position=0, alt_vi="Ảnh", alt_en="Photo"
        )
        db.add(shown)
        db.flush()
        photo_id = shown.id
    (tmp_path / f"{photo_id}.jpg").write_bytes(b"fixture")
    photo = f"/api/catalogue/photos/{photo_id}"
    order_path, open_link = guest_order_by_mail(buyer, sku, stores[0])
    open_link()
    with Session(database_engine()) as db, db.begin():
        db.get_one(ProductPhoto, photo_id).retired = True
    member = member_login()
    login = buyer.post("/api/auth/login", headers=headers, json=member)
    assert login.status_code == 200, login.text
    assert buyer.get(photo).status_code == 200
    end_sessions(member["email"])
    assert buyer.get(order_path).status_code == 401
    assert buyer.get(photo).status_code == 404


def test_a_new_password_keeps_the_guest_of_this_browser(
    checkout_data: tuple[TestClient, str, list[int]],
) -> None:
    buyer, _, _ = checkout_data
    start_guest(buyer)
    token = buyer.cookies.get(guest_cookie)
    assert token
    email = f"{uuid4().hex}@example.test"
    with Session(database_engine()) as db, db.begin():
        db.add(User(email=email, password_hash=passwords.hash("member password")))
    login = {"email": email, "password": "member password"}
    assert buyer.post("/api/auth/login", headers=headers, json=login).is_success
    changed = buyer.post(
        "/api/me/password",
        headers=headers,
        json={"current_password": "member password", "password": "another password"},
    )
    assert changed.status_code == 204, changed.text
    with Session(database_engine()) as db:
        found = select(GuestSession.id).where(
            GuestSession.token_hash == token_hash(token)
        )
        assert db.scalar(found) is not None


def test_fee_only_quote_respects_charge_minimum(
    checkout_data: tuple[TestClient, str, list[int]],
    full_cap: None,
) -> None:
    client, sku, stores = checkout_data
    code = add_code(sku)
    engine = database_engine()
    with Session(engine) as db, db.begin():
        db.add(DeliveryLocality(code=sku))
        db.flush()
        db.add(ShippingWeightBand(locality=sku, max_weight_grams=10_000, fee_vnd=10000))
        db.add(DeliveryCoverage(locality=sku, store_id=stores[0], lead_days=1))
    body = pay_request(
        client,
        sku,
        1,
        discount_codes=[code],
        delivery_locality=sku,
        delivery_address="Example address",
    )
    with Session(engine) as db, db.begin():
        quote = db.get(Quote, UUID(str(body["quote_id"])))
        assert quote is not None
        assert quote.snapshot["quote"]["total_minor"] == 10_000
        band = db.get(ShippingWeightBand, (sku, 10_000))
        assert band is not None
        band.fee_vnd = 9999
        band.revision += 1
    response = client.post(
        "/api/orders", headers={**headers, "Idempotency-Key": "minimum"}, json=body
    )
    assert response.status_code == 409
    assert response.json()["detail"]["code"] == "charge_below_minimum"


def test_session_request_is_frozen_with_opaque_metadata_and_total(
    checkout_data: tuple[TestClient, str, list[int]],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client, sku, stores = checkout_data
    code = add_code(sku, value=2000)
    body = pay_request(client, sku, 2, discount_codes=[code], pickup_store_id=stores[0])
    pay_headers = {**headers, "Idempotency-Key": "frozen"}
    paid = client.post("/api/orders", headers=pay_headers, json=body)
    assert paid.status_code == 201, paid.text
    order_id = UUID(paid.json()["order_id"])
    with Session(database_engine()) as db:
        job = db.get(OutboxJob, f"create_session:{order_id}")
        assert job is not None
        saved = job.payload
        request = saved["request"]
        assert saved["idempotency_key"] == f"tori-session:{order_id}"
        assert request["metadata"] == request["payment_intent_data"]["metadata"]
        assert request["metadata"] == {
            "order_id": str(order_id),
            "attempt_id": str(order_id),
            "checkout_id": body["checkout_id"],
        }
        assert request["return_url"] == f"{origin}/orders/{order_id}"
        assert request["mode"] == "payment" and request["ui_mode"] == "elements"
        assert request["customer_email"] == body["email"]
        assert (
            request["allowed_payment_method_types"] == ["card"]
            and "expires_at" not in request
        )
        assert len(request["line_items"]) == 1
        item = request["line_items"][0]
        assert item["quantity"] == 2 and item["price_data"]["unit_amount"] == 5_200_100
    monkeypatch.setenv("APP_ORIGIN", "https://changed.example.test")
    replay = client.post(
        "/api/orders",
        headers={**pay_headers, "Origin": "https://changed.example.test"},
        json=body,
    )
    assert replay.status_code == 201 and replay.json()["order_id"] == str(order_id)
    retry = client.post(
        "/api/orders",
        headers={"Origin": "https://changed.example.test", "Idempotency-Key": "retry"},
        json=body,
    )
    assert retry.status_code == 409, retry.text
    assert retry.json()["detail"]["code"] == "payment_unresolved"
    with Session(database_engine()) as db:
        job = db.get(OutboxJob, f"create_session:{order_id}")
        assert job is not None and job.payload == saved
        assert db.scalars(
            select(Order.id).where(Order.checkout_id == UUID(str(body["checkout_id"])))
        ).all() == [order_id]
        assert db.scalars(
            select(OutboxJob.kind).where(OutboxJob.order_id == order_id)
        ).all() == ["create_session"]


class FakeStripe:
    signing_key = b"whsec_local_test_fixture_signature"

    def __init__(self) -> None:
        self.signature_verifier = StripeAdapter(
            "sk_test_fixture", self.signing_key.decode()
        )
        self.sessions: dict[str, SessionObservation] = {}
        self.requests: dict[str, dict[str, Any]] = {}
        self.creates: dict[UUID, int] = {}
        self.lose_response_for: UUID | None = None

    def verify(self, body: bytes, signature: str, now: datetime) -> ProviderEvent:
        return self.signature_verifier.verify(body, signature, now)

    def create(self, request: dict[str, Any], key: str) -> SessionObservation:
        refs = request["metadata"]
        order_id = UUID(refs["order_id"])
        self.creates[order_id] = self.creates.get(order_id, 0) + 1
        if key in self.requests:
            assert self.requests[key] == request
            existing = self.find(order_id)
            assert existing is not None
            return existing
        self.requests[key] = request
        session_id = f"cs_test_{order_id.hex}"
        result = SessionObservation(
            session_id=session_id,
            order_id=order_id,
            checkout_id=UUID(refs["checkout_id"]),
            attempt_id=UUID(refs["attempt_id"]),
            currency=request["currency"].upper(),
            amount_minor=sum(
                line["quantity"] * line["price_data"]["unit_amount"]
                for line in request["line_items"]
            ),
            status="open",
            client_secret=f"{session_id}_fixture",
        )
        self.sessions[session_id] = result
        if self.lose_response_for == order_id:
            raise TimeoutError("Fixture lost the response after commit")
        return result

    def find(self, order_id: UUID) -> SessionObservation | None:
        return next(
            (value for value in self.sessions.values() if value.order_id == order_id),
            None,
        )

    def retrieve(self, session_id: str) -> SessionObservation:
        return self.sessions[session_id]

    def expire(self, session_id: str) -> None:
        session = self.retrieve(session_id)
        if session.status == "open":
            self.sessions[session_id] = replace(
                session,
                status="expired",
                client_secret=None,
                definitive_no_capture=True,
            )

    def observe_event(self, event: ProviderEvent) -> SessionObservation:
        return self.retrieve(event.object_id)

    def fixture(
        self, session_id: str, kind: str, event_id: str, *, live: bool = False
    ) -> tuple[bytes, dict[str, str]]:
        body = json.dumps(
            {
                "id": event_id,
                "type": kind,
                "object": "event",
                "livemode": live,
                "data": {"object": {"id": session_id}},
            }
        ).encode()
        now = int(datetime.now(UTC).timestamp())
        signed = f"{now}.".encode() + body
        mac = hmac.new(self.signing_key, signed, hashlib.sha256).hexdigest()
        return body, {
            "Stripe-Signature": f"t={now},v1={mac}",
            "Content-Type": "application/json",
        }


@pytest.fixture
def stripe_fake() -> Iterator[FakeStripe]:
    fake = FakeStripe()
    app.dependency_overrides[payment_adapter] = lambda: fake
    try:
        yield fake
    finally:
        app.dependency_overrides.pop(payment_adapter, None)


@pytest.mark.parametrize("outcome", ["expired", "paid_first", "paid_during_cancel"])
def test_customer_card_cancellation_waits_for_provider(
    checkout_data: tuple[TestClient, str, list[int]],
    stripe_fake: FakeStripe,
    outcome: str,
) -> None:
    buyer, sku, stores = checkout_data
    login = buyer.post("/api/auth/login", headers=headers, json=member_login())
    assert login.status_code == 200, login.text
    body = pay_request(
        buyer, sku, 1, pickup_store_id=stores[0], pickup_slot_id=pickup_slot(stores[0])
    )
    cancel_key = {**headers, "Idempotency-Key": "cancel-hold"}
    placed = buyer.post(
        "/api/orders", headers={**headers, "Idempotency-Key": "place-hold"}, json=body
    )
    assert placed.status_code == 201, placed.text
    order_id = UUID(placed.json()["order_id"])
    path = f"/api/orders/{order_id}"
    engine = database_engine()
    payment_tick(engine, stripe_fake)
    session = stripe_fake.find(order_id)
    assert session is not None
    detail = buyer.get(path).json()
    summary = next(
        row
        for row in buyer.get("/api/me/orders").json()
        if row["order_id"] == str(order_id)
    )
    assert detail["card_hold_until"] == summary["card_hold_until"] == detail["deadline"]
    revision = {"revision": detail["revision"], "pending_card": True}
    with TestClient(app, base_url=origin) as other:
        assert (
            other.post(f"{path}/cancel", headers=cancel_key, json=revision).status_code
            == 401
        )
        start_guest(other)
        assert (
            other.post(f"{path}/cancel", headers=cancel_key, json=revision).status_code
            == 404
        )
    paid = replace(
        session, status="paid", intent_id=f"pi_{order_id.hex}", client_secret=None
    )
    if outcome == "paid_first":
        stripe_fake.sessions[session.session_id] = paid
        buyer.get(f"{path}/session")
        refused = buyer.post(f"{path}/cancel", headers=cancel_key, json=revision)
        assert refused.status_code == 409
        assert buyer.get(path).json()["state"] == "kept"
        return
    requested = buyer.post(f"{path}/cancel", headers=cancel_key, json=revision)
    assert requested.status_code == 200, requested.text
    assert (
        buyer.post(f"{path}/cancel", headers=cancel_key, json=revision).json()
        == requested.json()
    )
    assert buyer.get(f"{path}/session").json() == {
        "state": "checking",
        "client_secret": None,
    }
    checking = buyer.get(path).json()
    assert checking["state"] == "checking" and not checking["cancelled"]
    assert checking["card_hold_until"] is None
    assert stripe_fake.retrieve(session.session_id).status == "open"
    with Session(engine) as db:
        assert (
            db.scalar(
                select(Inventory.held)
                .join(Variant)
                .where(Variant.sku == sku, Inventory.store_id == stores[0])
            )
            == 1
        )

    paid_during_cancel = outcome == "paid_during_cancel"
    if paid_during_cancel:
        stripe_fake.sessions[session.session_id] = paid
    payment_tick(engine, stripe_fake)
    final = buyer.get(path).json()
    assert final["state"] == "closed" and final["cancelled"]
    with Session(engine) as db:
        payment = db.get_one(Payment, order_id)
        assert payment.state == ("reversal_due" if paid_during_cancel else "closed")
        assert (
            db.scalar(
                select(Inventory.held)
                .join(Variant)
                .where(Variant.sku == sku, Inventory.store_id == stores[0])
            )
            == 0
        )
    assert stripe_fake.retrieve(session.session_id).status == (
        "paid" if paid_during_cancel else "expired"
    )


def test_payment_worker_queues_confirmation_push_without_the_private_key(
    checkout_data: tuple[TestClient, str, list[int]],
    stripe_fake: FakeStripe,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    buyer, sku, stores = checkout_data
    engine = database_engine()
    email = f"{sku}@example.test"
    with Session(engine) as db, db.begin():
        db.add(User(email=email, password_hash=passwords.hash("local-test")))
    monkeypatch.setenv("TORI_ORDER_PUSH_ENABLED", "1")
    monkeypatch.setattr("tori.notifications.vapid_public_key", lambda: "fixture")
    monkeypatch.setattr("tori.push.vapid_public_key", lambda: "")
    assert (
        buyer.post(
            "/api/auth/login",
            headers=headers,
            json={"email": email, "password": "local-test"},
        ).status_code
        == 200
    )
    assert (
        buyer.post(
            "/api/me/push/subscribe",
            headers=headers,
            json={
                "endpoint": f"https://fcm.googleapis.com/fcm/send/{sku}",
                "keys": {"p256dh": "fixture", "auth": "fixture"},
            },
        ).status_code
        == 204
    )
    placed = buyer.post(
        "/api/orders",
        headers={**headers, "Idempotency-Key": "push-confirmation"},
        json=pay_request(
            buyer,
            sku,
            1,
            pickup_store_id=stores[0],
            pickup_slot_id=pickup_slot(stores[0]),
        ),
    )
    assert placed.status_code == 201, placed.text
    order_id = UUID(placed.json()["order_id"])
    assert run_one(engine, stripe_fake)
    session = stripe_fake.find(order_id)
    assert session is not None
    paid = replace(
        session, status="paid", intent_id=f"pi_test_{sku}", client_secret=None
    )
    push_key = f"push:{order_id}:order_confirmed"
    notice_id = None
    for event, observation in (
        ("wrong_amount", replace(paid, amount_minor=1)),
        ("confirmed", paid),
        ("replayed", paid),
    ):
        stripe_fake.sessions[session.session_id] = observation
        body, signature = stripe_fake.fixture(
            session.session_id, "checkout.session.completed", f"evt_{event}_{sku}"
        )
        response = buyer.post("/api/webhooks/stripe", content=body, headers=signature)
        assert response.status_code == 204
        assert run_one(engine, stripe_fake, inbox=True)
        with Session(engine) as db:
            payment = db.get_one(Payment, order_id)
            job = db.get(OutboxJob, push_key)
            if event == "wrong_amount":
                assert payment.state != "captured" and job is None
            else:
                assert payment.state == "captured"
                assert job is not None
                assert len(job.payload["pending_subscriptions"]) == 1
                if notice_id is not None:
                    assert job.payload["notice_id"] == notice_id
                notice_id = job.payload["notice_id"]


def test_signed_inbox_duplicate_reordered_and_mismatched_events(
    checkout_data: tuple[TestClient, str, list[int]],
    stripe_fake: FakeStripe,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client, sku, stores = checkout_data
    body = pay_request(client, sku, 2, pickup_store_id=stores[0])
    response = client.post(
        "/api/orders", headers={**headers, "Idempotency-Key": "signed"}, json=body
    )
    assert response.status_code == 201, response.text
    order_id = UUID(response.json()["order_id"])
    engine = database_engine()
    payment_tick(engine, stripe_fake)
    session = stripe_fake.find(order_id)
    assert session is not None
    resume = client.get(f"/api/orders/{order_id}/session")
    assert resume.json() == {"state": "open", "client_secret": session.client_secret}
    assert resume.headers["cache-control"] == "no-store"
    with TestClient(app, base_url=origin) as other:
        start_guest(other)
        assert other.get(f"/api/orders/{order_id}/session").status_code == 404

    path = "/api/webhooks/stripe"
    kind = "checkout.session.completed"
    event_id = f"evt_paid_{sku}"
    raw, signature = stripe_fake.fixture(session.session_id, kind, event_id)
    assert client.post(path, content=raw + b" ", headers=signature).status_code == 400
    live_raw, live_signature = stripe_fake.fixture(
        session.session_id, kind, event_id, live=True
    )
    assert (
        client.post(path, content=live_raw, headers=live_signature).status_code == 400
    )
    with Session(engine) as db:
        inbox_before = db.scalar(select(func.count()).select_from(EventInbox))
    no_header = client.post(
        path, content=raw, headers={"Content-Type": "application/json"}
    )
    assert no_header.status_code == 400
    assert no_header.json()["detail"] == {"code": "invalid_webhook"}
    sig_value = signature["Stripe-Signature"]
    oversized_sig = sig_value + ",pad=" + "a" * (4097 - len(sig_value) - 5)
    assert len(oversized_sig) == 4097
    long_header = client.post(
        path,
        content=raw,
        headers={**signature, "Stripe-Signature": oversized_sig},
    )
    assert long_header.status_code == 400
    assert long_header.json()["detail"] == {"code": "invalid_webhook"}
    big_raw = raw[:-1] + b" " * (256_001 - len(raw)) + raw[-1:]
    assert len(big_raw) == 256_001
    big_ts = int(datetime.now(UTC).timestamp())
    big_mac = hmac.new(
        stripe_fake.signing_key, f"{big_ts}.".encode() + big_raw, hashlib.sha256
    ).hexdigest()
    too_large = client.post(
        path,
        content=big_raw,
        headers={
            "Stripe-Signature": f"t={big_ts},v1={big_mac}",
            "Content-Type": "application/json",
        },
    )
    assert too_large.status_code == 413
    assert too_large.json()["detail"] == {"code": "webhook_too_large"}
    app.dependency_overrides[payment_adapter] = lambda: StripeAdapter(
        "sk_test_fixture", ""
    )
    try:
        missing_secret = client.post(path, content=raw, headers=signature)
    finally:
        app.dependency_overrides[payment_adapter] = lambda: stripe_fake
    assert missing_secret.status_code == 503
    assert missing_secret.json()["detail"] == {"code": "payment_adapter_unavailable"}
    fail_event_id = f"evt_db_fail_{sku}"
    fail_raw, fail_sig = stripe_fake.fixture(session.session_id, kind, fail_event_id)
    original_execute = Session.execute

    def fail_inbox_insert(
        self: Session, statement: Any, *args: Any, **kwargs: Any
    ) -> Any:
        text_sql = str(statement)
        if "INSERT" in text_sql.upper() and "event_inbox" in text_sql:
            raise SQLAlchemyError("simulated write failure")
        return original_execute(self, statement, *args, **kwargs)

    with monkeypatch.context() as patches:
        patches.setattr(Session, "execute", fail_inbox_insert)
        failed_write = client.post(path, content=fail_raw, headers=fail_sig)
    assert failed_write.status_code == 503
    assert failed_write.json()["detail"] == {"code": "webhook_persistence_failed"}
    with Session(engine) as db:
        assert db.scalar(select(func.count()).select_from(EventInbox)) == inbox_before
        assert db.get(EventInbox, fail_event_id) is None
    both = Barrier(2)

    def deliver_fixture() -> int:
        with TestClient(app, base_url=origin) as webhook_client:
            both.wait(timeout=5)
            delivered = webhook_client.post(path, content=raw, headers=signature)
            return int(delivered.status_code)

    with ThreadPoolExecutor(max_workers=2) as pool:
        deliveries = [pool.submit(deliver_fixture) for _ in range(2)]
        assert [delivery.result(timeout=10) for delivery in deliveries] == [204, 204]
    with Session(engine) as db:
        event = db.get(EventInbox, event_id)
        assert (
            event is not None
            and event.status == "pending"
            and event.lease_generation == 0
        )
    intent_id = f"pi_test_{sku}"
    stripe_fake.sessions[session.session_id] = replace(
        session, status="paid", intent_id=intent_id, client_secret=None
    )
    assert run_one(engine, stripe_fake, inbox=True)

    stale_raw, stale_signature = stripe_fake.fixture(
        session.session_id, "checkout.session.expired", f"evt_old_{sku}"
    )
    assert (
        client.post(path, content=stale_raw, headers=stale_signature).status_code == 204
    )
    assert run_one(engine, stripe_fake, inbox=True)

    invalid_raw, invalid_signature = stripe_fake.fixture(
        session.session_id, kind, f"evt_mismatch_{sku}"
    )
    stripe_fake.sessions[session.session_id] = replace(session, amount_minor=1)
    assert (
        client.post(path, content=invalid_raw, headers=invalid_signature).status_code
        == 204
    )
    assert run_one(engine, stripe_fake, inbox=True)
    with Session(engine) as db:
        event = db.get(EventInbox, f"evt_mismatch_{sku}")
        assert event is not None and event.status == "quarantined"
        decision = db.get(CaptureDecision, intent_id)
        assert decision is not None and decision.outcome == "sale"
        assert db.scalars(
            select(OutboxJob.kind).where(
                OutboxJob.order_id == order_id, OutboxJob.kind == "confirm_order"
            )
        ).all() == ["confirm_order"]


def test_lost_response_recovers_session_and_never_replays_creation_after_expiry(
    checkout_data: tuple[TestClient, str, list[int]],
    stripe_fake: FakeStripe,
) -> None:
    client, sku, stores = checkout_data
    body = pay_request(client, sku, 2, pickup_store_id=stores[0])
    response = client.post(
        "/api/orders", headers={**headers, "Idempotency-Key": "ambiguous"}, json=body
    )
    assert response.status_code == 201, response.text
    order_id = UUID(response.json()["order_id"])
    engine = database_engine()
    stripe_fake.lose_response_for = order_id
    # Simulate a worker restart between the Pay commit and the provider send.
    payment_tick(engine, stripe_fake)
    session = stripe_fake.find(order_id)
    assert session is not None
    assert stripe_fake.creates[order_id] == 1
    with Session(engine) as db, db.begin():
        payment = db.get(Payment, order_id)
        assert payment is not None and payment.first_sent_at is not None
        job = db.get(OutboxJob, f"create_session:{order_id}")
        assert job is not None and job.lease_generation == 1
        job.next_run_at = database_time(db)
    make_overdue(order_id)
    payment_tick(engine, stripe_fake)
    assert stripe_fake.creates[order_id] == 1
    assert stripe_fake.retrieve(session.session_id).status == "expired"
    with Session(engine) as db:
        payment = db.get(Payment, order_id)
        assert (
            payment is not None
            and payment.state == "closed"
            and payment.provider_session_id == session.session_id
        )
    resume = client.get(f"/api/orders/{order_id}/session")
    assert resume.json() == {"state": "closed", "client_secret": None}


def test_expiry_of_unstarted_job_never_calls_provider(
    checkout_data: tuple[TestClient, str, list[int]],
    stripe_fake: FakeStripe,
) -> None:
    client, sku, stores = checkout_data
    body = pay_request(client, sku, 2, pickup_store_id=stores[0])
    response = client.post(
        "/api/orders", headers={**headers, "Idempotency-Key": "never-send"}, json=body
    )
    assert response.status_code == 201, response.text
    order_id = UUID(response.json()["order_id"])
    make_overdue(order_id)
    engine = database_engine()
    payment_tick(engine, stripe_fake)
    assert order_id not in stripe_fake.creates
    with Session(engine) as db:
        payment = db.get(Payment, order_id)
        assert (
            payment is not None
            and payment.state == "closed"
            and payment.first_sent_at is None
        )


def test_expiry_event_does_not_clear_fence_and_lost_lease_rolls_back_sale(
    checkout_data: tuple[TestClient, str, list[int]],
    stripe_fake: FakeStripe,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client, sku, stores = checkout_data
    body = pay_request(client, sku, 2, pickup_store_id=stores[0])
    response = client.post(
        "/api/orders", headers={**headers, "Idempotency-Key": "lease"}, json=body
    )
    assert response.status_code == 201, response.text
    order_id = UUID(response.json()["order_id"])
    engine = database_engine()
    payment_tick(engine, stripe_fake)
    session = stripe_fake.find(order_id)
    assert session is not None
    stripe_fake.sessions[session.session_id] = replace(
        session, status="expired", client_secret=None
    )
    raw, signature = stripe_fake.fixture(
        session.session_id, "checkout.session.expired", f"evt_expiry_{sku}"
    )
    assert (
        client.post("/api/webhooks/stripe", content=raw, headers=signature).status_code
        == 204
    )
    assert run_one(engine, stripe_fake, inbox=True)
    with Session(engine) as db:
        order = db.get(Order, order_id)
        assert order is not None and order.state == "checking"
        assert db.scalars(
            select(Hold.state).where(Hold.order_id == order_id)
        ).all() == ["released", "released"]
    blocked = client.post(
        "/api/orders", headers={**headers, "Idempotency-Key": "replacement"}, json=body
    )
    assert blocked.json()["detail"]["code"] == "payment_unresolved"

    intent_id = f"pi_late_{sku}"
    event_id = f"evt_late_{sku}"
    stripe_fake.sessions[session.session_id] = replace(
        session, status="paid", intent_id=intent_id
    )
    raw, signature = stripe_fake.fixture(
        session.session_id, "checkout.session.completed", event_id
    )
    assert (
        client.post("/api/webhooks/stripe", content=raw, headers=signature).status_code
        == 204
    )
    original_observer = stripe_fake.observe_event

    def lease_lost(event: ProviderEvent) -> SessionObservation:
        with Session(engine) as db, db.begin():
            inbox = db.get(EventInbox, event.id, with_for_update=True)
            assert inbox is not None and inbox.status == "leased"
            inbox.lease_generation += 1
            inbox.status = "pending"
        return original_observer(event)

    with monkeypatch.context() as patches:
        patches.setattr(stripe_fake, "observe_event", lease_lost)
        assert run_one(engine, stripe_fake, inbox=True)
    with Session(engine) as db:
        assert db.get(CaptureDecision, intent_id) is None
        order = db.get(Order, order_id)
        assert order is not None and order.state == "checking"
    assert run_one(engine, stripe_fake, inbox=True)
    with Session(engine) as db:
        decision = db.get(CaptureDecision, intent_id)
        order = db.get(Order, order_id)
        assert decision is not None and decision.outcome == "sale"
        assert order is not None and order.state == "kept"
        inbox = db.get(EventInbox, event_id)
        assert (
            inbox is not None and inbox.status == "done" and inbox.lease_generation == 3
        )


def test_free_assessment_booking_replays_without_checkout_order(
    checkout_data: tuple[TestClient, str, list[int]],
) -> None:
    client, _, stores = checkout_data
    with Session(database_engine()) as db, db.begin():
        day = max(
            database_time(db).astimezone(local_time).date(),
            db.scalar(select(func.max(WorkshopDay.day))) or database_time(db).date(),
        ) + timedelta(days=3)
        db.add(WorkshopDay(store_id=stores[0], day=day, intervals=[[480, 540]]))
    url = "/api/bookings/assessments"
    availability = f"/api/workshop/availability?store_id={stores[0]}&day={day}&service=repair-assessment"
    before = client.get(availability).json()
    first, second, last = before["starts_at"]
    body = {
        "store_id": stores[0],
        "starts_at": first,
        "service_revision": 1,
        "contact": "0901234567",
    }
    key = {**headers, "Idempotency-Key": "assessment-1"}
    session = client.post("/api/bookings/assessment-session", headers=headers)
    assert session.status_code == 204 and "HttpOnly" in session.headers["set-cookie"]
    booked = client.post(url, json=body, headers=key)
    assert booked.status_code == 201, booked.text
    booking = booked.json()
    assert booking["order_id"] is None and booking["net_minor"] == 0
    assert booking["state"] == "booked"
    assert client.post(url, json=body, headers=key).json() == booking
    assert (
        client.post(url, json={**body, "starts_at": second}, headers=key).status_code
        == 409
    )
    assert client.get(availability).json()["starts_at"] == [last]
    path = f"/api/bookings/{booking['id']}"
    with TestClient(app, base_url=origin) as other:
        start_guest(other)
        assert other.get(path).status_code == 404
        overlap = other.post(url, json=body, headers=key)
        assert overlap.json()["detail"]["code"] == "workshop_unavailable"
    cancelled = client.post(f"{path}/cancel", json={"revision": 1}, headers=headers)
    assert cancelled.json()["state"] == "cancelled_by_customer"
    assert client.get(availability).json()["starts_at"] == before["starts_at"]


def test_repair_quote_requires_fresh_exact_consent_and_releases_future_work(
    checkout_data: tuple[TestClient, str, list[int]],
) -> None:
    buyer, sku, stores = checkout_data
    pin, _ = measured_fit(sku, stores[0])
    with Session(database_engine()) as db, db.begin():
        evidence = db.get(HardwareFitEvidence, int(pin))
        assert evidence is not None
        variant_id = evidence.attachment_variant_id
        today = database_time(db).astimezone(local_time).date()
        day = max(
            today, db.scalar(select(func.max(WorkshopDay.day))) or today
        ) + timedelta(days=3)
        db.add(WorkshopDay(store_id=stores[0], day=day, intervals=[[480, 570]]))
    start = datetime.combine(day, datetime.min.time(), local_time) + timedelta(hours=8)
    start_guest(buyer)
    booked = buyer.post(
        "/api/bookings/assessments",
        headers={**headers, "Idempotency-Key": "repair-input"},
        json={
            "store_id": stores[0],
            "starts_at": start.isoformat(),
            "service_revision": 1,
            "contact": "0901234567",
        },
    )
    assert booked.status_code == 201, booked.text
    booking_id = booked.json()["id"]
    public = f"/api/bookings/{booking_id}"
    private = f"/api/admin/bookings/{booking_id}"
    repair_start = (start + timedelta(minutes=30)).isoformat()
    line = {
        "kind": "labour",
        "description": "Replace cable",
        "amount_vnd": 150000,
        "minutes": 60,
    }
    part = {"variant_id": variant_id, "lot": "tested-attachment", "quantity": 1}
    part_line = {
        "kind": "part",
        "description": "Verified replacement",
        "amount_vnd": 50000,
        "part": part,
        "fit_evidence_id": int(pin),
    }
    quote = {
        "previous_version": 0,
        "reason": "Cable binds",
        "starts_at": repair_start,
        "lines": [line, part_line],
    }
    accept = {"version": 1, "decision": "accepted"}
    with (
        TestClient(app, base_url=origin, client=(uuid4().hex, 50000)) as staff,
        TestClient(app, base_url=origin, client=(uuid4().hex, 50000)) as other,
    ):
        staff_login(staff, stores[0])
        staff_login(other, stores[1])
        wrong_store = other.post(f"{private}/quotes", json=quote, headers=headers)
        assert wrong_store.status_code == 404
        assert (
            staff.post(f"{private}/quotes", json=quote, headers=headers).status_code
            == 409
        )
        assert (
            staff.post(
                f"{private}/check-in", json={"revision": 1}, headers=headers
            ).status_code
            == 200
        )
        assert (
            staff.post(
                f"{private}/complete", json={"revision": 2}, headers=headers
            ).status_code
            == 200
        )
        first = staff.post(f"{private}/quotes", json=quote, headers=headers)
        assert first.status_code == 201, first.text
        public_quote = buyer.get(f"{public}/quote").json()
        assert public_quote["total_vnd"] == 200000
        assert first.json()["lines"][1]["part"] == part
        for scope in ("lines", "added", "removed"):
            for item in public_quote[scope]:
                assert "fit_evidence_id" not in item
                if item["part"] is not None:
                    assert item["part"] == {"quantity": 1}
        approved = buyer.post(f"{public}/consent", json=accept, headers=headers)
        assert approved.status_code == 200, approved.text
        assert approved.json()["work_state"] == "booked"
        assert approved.json()["lines"][1]["part"] == {"quantity": 1}
        assert "fit_evidence_id" not in approved.json()["lines"][1]
        calendar_path = f"/api/admin/workshop-calendar/{stores[0]}/{day}"
        calendar = staff.get(calendar_path)
        assert calendar.status_code == 200, calendar.text
        assessment, repair = calendar.json()["bookings"]
        assert assessment["name_vi"] == "Đánh giá sửa chữa"
        assert (repair["name_en"], repair["name_vi"]) == ("Repair", "Sửa xe")
        assert buyer.get(public).json()["name_vi"] == "Đánh giá sửa chữa"
        assert assessment["id"] == booking_id
        assert assessment["visit_id"] == repair["visit_id"] == booking_id
        assert assessment["contact"] == repair["contact"] == "0901234567"
        linked = {"view": "active", "visit": booking_id}
        assert (
            staff.get("/api/admin/workshop/assessments", params=linked).json()[0]["id"]
            == booking_id
        )
        assert other.get("/api/admin/workshop/assessments", params=linked).json() == []
        assert assessment["order_id"] is None
        assert repair["order_id"] is None and repair["name"] == "Repair"
        assert "held_parts" not in approved.json()
        assert "consumed_parts" not in buyer.get(f"{public}/quote").json()
        assert other.get(f"{private}/quote").status_code == 404
        first_stock = staff.get(f"{private}/quote").json()
        assert first_stock["held_parts"] == [part]
        assert first_stock["consumed_parts"] == []
        assert (
            buyer.post(f"{public}/consent", json=accept, headers=headers).json()
            == approved.json()
        )
        availability = f"/api/workshop/availability?store_id={stores[0]}&day={day}&service=repair-assessment"
        assert buyer.get(availability).json()["starts_at"] == []
        revised = staff.post(
            f"{private}/quotes",
            headers=headers,
            json={
                **quote,
                "previous_version": 1,
                "reason": "Additional adjustment",
                "lines": [{**line, "amount_vnd": 175000}, part_line],
            },
        )
        assert revised.status_code == 201, revised.text
        assert revised.json()["delta_vnd"] == 25000
        assert revised.json()["decision"] is None
        assert len(buyer.get(availability).json()["starts_at"]) == 3
        assert [row["id"] for row in staff.get(calendar_path).json()["bookings"]] == [
            booking_id
        ]
        assert (
            buyer.post(f"{public}/consent", json=accept, headers=headers).json()[
                "detail"
            ]["code"]
            == "repair_quote_changed"
        )
        refused = buyer.post(
            f"{public}/consent",
            json={"version": 2, "decision": "refused"},
            headers=headers,
        )
        assert refused.json()["decision"] == "refused"
        assert (
            buyer.post(
                f"{public}/consent", json={**accept, "version": 2}, headers=headers
            ).status_code
            == 409
        )
        draft = staff.post(
            f"{private}/quotes",
            headers=headers,
            json={**quote, "previous_version": 2, "reason": " "},
        )
        assert draft.json()["complete"] is False
        assert (
            buyer.post(
                f"{public}/consent", json={**accept, "version": 3}, headers=headers
            ).json()["detail"]["code"]
            == "repair_scope_incomplete"
        )
        with Session(database_engine()) as db, db.begin():
            tested = db.get(Inventory, (stores[0], variant_id, "tested-attachment"))
            alternate = db.get(Inventory, (stores[0], variant_id, "replacement"))
            assert tested is not None and tested.held == 0 and tested.on_hand == 1
            assert (
                alternate is not None and alternate.held == 0 and alternate.on_hand == 3
            )
        first_repair = staff.post(
            f"{private}/quotes", headers=headers, json={**quote, "previous_version": 3}
        )
        assert first_repair.status_code == 201, first_repair.text
        approved = buyer.post(
            f"{public}/consent", json={**accept, "version": 4}, headers=headers
        )
        assert approved.status_code == 200, approved.text
        with Session(database_engine()) as db, db.begin():
            version = db.get(RepairQuote, (UUID(booking_id), 4))
            assert version is not None and version.work_booking_id is not None
            work_id = version.work_booking_id
            work = db.get(Booking, work_id)
            tested = db.get(Inventory, (stores[0], variant_id, "tested-attachment"))
            assert work is not None and tested is not None and tested.held == 1
            past = database_time(db).astimezone(local_time).date() - timedelta(days=40)
            earliest = db.scalar(
                select(func.min(WorkshopDay.day)).where(
                    WorkshopDay.store_id == work.store_id
                )
            )
            if earliest is not None:
                past = min(past, earliest - timedelta(days=1))
            db.add(
                WorkshopDay(store_id=work.store_id, day=past, intervals=[[480, 570]])
            )
            db.flush()
            work.day = past
            work.starts_at = datetime.combine(
                past, datetime.min.time(), local_time
            ) + timedelta(hours=8)
            work.ends_at = work.starts_at + timedelta(minutes=60)
        blocked = staff.post(
            f"{private}/quotes", headers=headers, json={**quote, "previous_version": 4}
        )
        assert blocked.json()["detail"]["code"] == "repair_work_report_required"
        record_work = {
            "version": 4,
            "minutes_worked": 25,
            "used_parts": [part],
            "finished": False,
        }
        reported = staff.post(
            f"{private}/repair-work", headers=headers, json=record_work
        )
        assert reported.status_code == 200, reported.text
        assert reported.json()["held_parts"] == []
        assert reported.json()["consumed_parts"] == [part]
        assert (
            staff.post(
                f"{private}/repair-work", headers=headers, json=record_work
            ).status_code
            == 409
        )
        amendment = staff.post(
            f"{private}/quotes", headers=headers, json={**quote, "previous_version": 4}
        )
        assert amendment.status_code == 201, amendment.text
        approved = buyer.post(
            f"{public}/consent", json={**accept, "version": 5}, headers=headers
        )
        assert approved.status_code == 200, approved.text
        assert approved.json()["minutes_remaining"] == 35
        resumed = staff.get(f"{private}/quote")
        assert resumed.status_code == 200, resumed.text
        assert resumed.json()["held_parts"] == []
        assert resumed.json()["consumed_parts"] == [part]
        with Session(database_engine()) as db, db.begin():
            tested = db.get(Inventory, (stores[0], variant_id, "tested-attachment"))
            consumed = db.get(Booking, work_id)
            assert tested is not None and tested.held == 0 and tested.on_hand == 0
            assert consumed is not None and consumed.state == "completed"
            assert consumed.ends_at - consumed.starts_at == timedelta(minutes=25)
            resumed_quote = db.get(RepairQuote, (UUID(booking_id), 5))
            assert resumed_quote is not None and resumed_quote.work_booking_id
            resumed_work = db.get(Booking, resumed_quote.work_booking_id)
            assert resumed_work is not None
            resumed_work.day = consumed.day
            resumed_work.starts_at = consumed.starts_at + timedelta(minutes=30)
            resumed_work.ends_at = resumed_work.starts_at + timedelta(minutes=45)
        report = {**record_work, "version": 5, "minutes_worked": 15}
        duplicate = staff.post(f"{private}/repair-work", headers=headers, json=report)
        assert duplicate.json()["detail"]["code"] == "repair_work_parts_not_held"
        elapsed = staff.post(
            f"{private}/repair-work", headers=headers, json={**report, "used_parts": []}
        )
        assert elapsed.status_code == 200, elapsed.text
        assert elapsed.json()["minutes_remaining"] == 20
        assert elapsed.json()["consumed_parts"] == [part]


def create_paid_split_delivery(
    client: TestClient,
    sku: str,
    stores: list[int],
    *,
    workshop: bool = False,
) -> UUID:
    engine = database_engine()
    with Session(engine) as db, db.begin():
        db.add(DeliveryLocality(code=sku))
        db.flush()
        db.add(
            ShippingWeightBand(locality=sku, max_weight_grams=10_000, fee_vnd=150000)
        )
        db.add_all(
            [
                DeliveryCoverage(locality=sku, store_id=stores[0], lead_days=1),
                DeliveryCoverage(locality=sku, store_id=stores[1], lead_days=2),
            ]
        )
    if workshop:
        with Session(engine) as db, db.begin():
            today = database_time(db).astimezone(local_time).date()
            day = max(
                today, db.scalar(select(func.max(WorkshopDay.day))) or today
            ) + timedelta(days=3)
            db.add(WorkshopDay(store_id=stores[0], day=day, intervals=[[480, 1020]]))
            start = datetime.combine(day, datetime.min.time(), local_time) + timedelta(
                hours=8
            )
        cart = client.get("/api/cart").json()
        edited = client.post(
            "/api/cart/services",
            headers=headers,
            json={
                "checkout_id": cart["checkout_id"],
                "revision": cart["revision"],
                "service": "quick-check",
                "store_id": stores[0],
                "starts_at": start.isoformat(),
            },
        )
        assert edited.status_code == 201, edited.text
    body = pay_request(
        client, sku, 2, delivery_locality=sku, delivery_address="Example address"
    )
    response = client.post(
        "/api/orders", headers={**headers, "Idempotency-Key": "split"}, json=body
    )
    assert response.status_code == 201, response.text
    order_id = UUID(response.json()["order_id"])
    with Session(engine) as db, db.begin():
        assert (
            decide_capture(
                db,
                order_id,
                f"split-{sku}",
                (13_340_250 if workshop else 13_150_250),
                "VND",
            )
            == "sale"
        )
    return order_id


def test_split_shipments_send_current_devices_resolvable_push_messages(
    checkout_data: tuple[TestClient, str, list[int]],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _, sku, stores = checkout_data
    engine = database_engine()
    email = f"{sku}@example.test"
    with Session(engine) as db, db.begin():
        db.add(User(email=email, password_hash=passwords.hash("local-test")))
    monkeypatch.setattr("tori.push.vapid_public_key", lambda: "fixture")
    monkeypatch.setattr("tori.notifications.vapid_public_key", lambda: "fixture")
    login = {"email": email, "password": "local-test"}
    push = "/api/me/push"
    sent: list[tuple[str, dict[str, str]]] = []

    def send(endpoint: str, p256dh: str, auth: str, data: dict[str, str]) -> str:
        sent.append((endpoint, data))
        return "sent"

    monkeypatch.setattr("tori.push.send_push", send)
    with (
        TestClient(app, base_url=origin, client=(sku, 5000), headers=headers) as buyer,
        TestClient(app, base_url=origin, headers=headers) as admin,
        TestClient(
            app, base_url=origin, client=(f"{sku}-late", 5000), headers=headers
        ) as late,
    ):
        assert buyer.post("/api/auth/login", json=login).status_code == 200
        endpoint = f"https://fcm.googleapis.com/fcm/send/{sku}"
        keys = {"p256dh": "fixture", "auth": "fixture"}
        subscription = {"endpoint": endpoint, "keys": keys}
        monkeypatch.setenv("TORI_ORDER_PUSH_ENABLED", "1")
        assert buyer.post(f"{push}/subscribe", json=subscription).status_code == 204
        monkeypatch.setenv("TORI_ORDER_PUSH_ENABLED", "0")
        order_id = create_paid_split_delivery(buyer, sku, stores)
        monkeypatch.setenv("TORI_ORDER_PUSH_ENABLED", "1")

        staff_login(admin, None)
        order = buyer.get(f"/api/orders/{order_id}").json()
        for parcel in order["shipments"]:
            action = f"/api/admin/orders/{order_id}/shipments/{parcel['id']}"
            response = admin.post(f"{action}/dispatch", json={"tracking": "TEST"})
            assert response.status_code == 200, response.text

        assert buyer.post(f"{push}/subscribe", json=subscription).status_code == 204
        assert late.post("/api/auth/login", json=login).status_code == 200
        refused = late.post(f"{push}/subscribe", json=subscription)
        assert refused.status_code == 409
        assert refused.json()["detail"]["code"] == "push_endpoint_in_use"
        assert (
            late.post(
                f"{push}/subscribe", json={"endpoint": f"{endpoint}-late", "keys": keys}
            ).status_code
            == 204
        )
        while deliver_push(engine):
            pass

        shipment_ids = set()
        for recipient, data in sent:
            assert recipient == endpoint
            response = buyer.post(f"{push}/message", json=data)
            assert response.status_code == 200, response.text
            assert response.headers["Cache-Control"] == "no-store"
            assert response.json() == {
                "kind": "order_shipped",
                "order_id": str(order_id),
                "order_code": str(order_id)[:8].upper(),
                "locale": "vi",
            }
            assert late.post(f"{push}/message", json=data).status_code == 404
            assert admin.post(f"{push}/message", json=data).status_code == 401
            assert (
                buyer.post(
                    f"{push}/message",
                    headers={"Origin": "https://other.example"},
                    json=data,
                ).status_code
                == 403
            )
            shipment_ids.add(data["notice_id"])
        assert len(sent) == len(shipment_ids) == 2
        assert buyer.post(f"{push}/unsubscribe").status_code == 204
        assert buyer.post(f"{push}/message", json=sent[0][1]).status_code == 404

    with Session(engine) as db:
        assert (
            db.scalar(
                select(OutboxJob).where(
                    OutboxJob.order_id == order_id,
                    OutboxJob.kind == "push_order_confirmed",
                )
            )
            is None
        )


def test_dispatch_and_cancel_race_is_all_or_nothing(
    checkout_data: tuple[TestClient, str, list[int]],
) -> None:
    client, sku, stores = checkout_data
    order_id = create_paid_split_delivery(client, sku, stores)
    path = f"/api/orders/{order_id}"
    detail = client.get(path).json()
    shipments = [item["id"] for item in detail["shipments"]]
    both = Barrier(2)
    with (
        TestClient(app, base_url=origin) as staff,
        ThreadPoolExecutor(max_workers=2) as pool,
    ):
        staff_login(staff, None)

        def dispatch_shipment() -> int:
            both.wait(timeout=5)
            res = staff.post(
                f"/api/admin/orders/{order_id}/shipments/{shipments[0]}/dispatch",
                headers=headers,
                json={"tracking": "TEST"},
            )
            return int(res.status_code)

        def cancel_shipments() -> int:
            both.wait(timeout=5)
            res = client.post(
                f"{path}/cancel",
                headers={**headers, "Idempotency-Key": "race"},
                json={"revision": detail["revision"], "shipment_ids": shipments},
            )
            return int(res.status_code)

        dispatch_result, cancel_result = (
            pool.submit(dispatch_shipment),
            pool.submit(cancel_shipments),
        )
        assert sorted(
            [dispatch_result.result(timeout=10), cancel_result.result(timeout=10)]
        ) == [200, 409]
    with Session(database_engine()) as db:
        statuses = set(
            db.scalars(select(Shipment.status).where(Shipment.order_id == order_id))
        )
        refunds = db.scalars(
            select(Refund.amount_minor).where(Refund.order_id == order_id)
        ).all()
        if statuses == {"cancelled"}:
            assert refunds == [13_150_250]
        else:
            assert statuses == {"shipped", "preparing"} and not refunds


def test_split_cancellation_refunds_delivery_once_and_checks_first_and_retried_send(
    checkout_data: tuple[TestClient, str, list[int]],
    stripe_fake: FakeStripe,
) -> None:
    client, sku, stores = checkout_data
    order_id = create_paid_split_delivery(client, sku, stores)
    path = f"/api/orders/{order_id}"
    detail = client.get(path).json()
    assert detail["aftercare"] == {
        "cancel_pickup": False,
        "cancel_shipment_ids": [shipment["id"] for shipment in detail["shipments"]],
        "return_units": [],
        "return_claims": [],
    }
    body = {
        "revision": detail["revision"],
        "shipment_ids": [detail["shipments"][0]["id"]],
    }
    first = {**headers, "Idempotency-Key": "partial"}
    result = client.post(f"{path}/cancel", headers=first, json=body)
    assert result.json()["refund_minor"] == 6_500_125, result.text
    assert client.get(path).json()["aftercare"]["cancel_shipment_ids"] == [
        detail["shipments"][1]["id"]
    ]
    assert (
        client.post(f"{path}/cancel", headers=first, json=body).json() == result.json()
    )
    second = client.post(
        f"{path}/cancel",
        headers={**headers, "Idempotency-Key": "last"},
        json={
            "revision": result.json()["revision"],
            "shipment_ids": [detail["shipments"][1]["id"]],
        },
    )
    assert second.json()["refund_minor"] == 6_650_125, second.text
    engine = database_engine()
    with Session(engine) as db:
        refund = db.scalar(
            select(Refund).where(
                Refund.order_id == order_id, Refund.includes_delivery_fee
            )
        )
        assert refund is not None
        refund_id = refund.id

    class FixtureRefunds:
        calls: list[str]
        dispute = True
        external = False
        fail = True
        seen: list[ProviderRefund]

        def __init__(self) -> None:
            self.calls = []
            self.seen = []

        def refund_event_intent(self, kind: str, object_id: str) -> str:
            assert kind == "refund.updated" and object_id == "refund-1"
            return f"split-{sku}"

        def check_charge(self, intent_id: str) -> ChargeSnapshot:
            self.calls.append("check")
            external = (
                (ProviderRefund("outside", None, 100, "succeeded"),)
                if self.external
                else ()
            )
            return ChargeSnapshot(
                intent_id, "VND", 13_150_250, self.dispute, (*self.seen, *external)
            )

        def submit(self, intent_id: str, amount_minor: int, key: str) -> ProviderRefund:
            assert self.calls[-1] == "check" and intent_id == f"split-{sku}"
            self.calls.append("submit")
            obs = ProviderRefund(
                f"refund-{len(self.seen)}",
                key,
                amount_minor,
                "failed" if self.fail else "succeeded",
            )
            self.seen.append(obs)
            return obs

    fake = FixtureRefunds()
    submit_refund(engine, fake, refund_id)
    assert fake.calls == ["check"]
    fake.dispute = False
    fake.external = True
    submit_refund(engine, fake, refund_id)
    assert fake.calls == ["check", "check"]
    fake.external = False
    submit_refund(engine, fake, refund_id)
    fake.dispute = True
    submit_refund(engine, fake, refund_id)
    fake.dispute = False
    fake.fail = False
    with Session(engine) as db, db.begin():
        db.execute(
            update(RefundAttempt)
            .where(RefundAttempt.refund_id == refund_id)
            .values(first_sent_at=RefundAttempt.first_sent_at - timedelta(minutes=10))
        )
    submit_refund(engine, fake, refund_id)
    assert fake.calls == [
        "check",
        "check",
        "check",
        "submit",
        "check",
        "check",
        "submit",
    ]
    with Session(engine) as db:
        attempts = db.scalars(
            select(RefundAttempt)
            .where(RefundAttempt.refund_id == refund_id)
            .order_by(RefundAttempt.generation)
        ).all()
        assert [attempt.status for attempt in attempts] == ["failed", "succeeded"]
        settled = db.get(Refund, refund_id)
        assert settled is not None and settled.status == "succeeded"

    event_id = f"evt_refund_{sku}"
    raw, signature = stripe_fake.fixture("refund-1", "refund.updated", event_id)
    assert (
        client.post("/api/webhooks/stripe", content=raw, headers=signature).status_code
        == 204
    )
    assert run_one(engine, stripe_fake, inbox=True, refunds=fake)
    with Session(engine) as db:
        event = db.get(EventInbox, event_id)
        assert event is not None and event.status == "done"


def test_return_cutoff_is_end_of_seventh_local_calendar_day() -> None:
    delivered = datetime(2026, 12, 20, 3, tzinfo=UTC)
    cutoff = return_cutoff(delivered)
    assert cutoff == datetime(2026, 12, 27, 17, tzinfo=UTC)
    last = cutoff - timedelta(microseconds=1)
    assert last.astimezone(local_time).isoformat() == "2026-12-27T23:59:59.999999+07:00"
    assert cutoff.astimezone(local_time).isoformat() == "2026-12-28T00:00:00+07:00"


def test_return_one_unit_uses_original_net_without_shipping(
    checkout_data: tuple[TestClient, str, list[int]],
) -> None:
    client, sku, stores = checkout_data
    order_id = create_paid_split_delivery(client, sku, stores)
    path = f"/api/orders/{order_id}"
    detail = client.get(path).json()
    shipment = detail["shipments"][0]["id"]
    unit = next(row["id"] for row in detail["units"] if row["shipment_id"] == shipment)
    with TestClient(app, base_url=origin) as admin:
        staff_login(admin, None)
        admin_path = f"/api/admin/orders/{order_id}"
        assert (
            admin.post(
                f"{admin_path}/shipments/{shipment}/dispatch",
                headers=headers,
                json={"tracking": "TEST"},
            ).status_code
            == 200
        )
        assert (
            admin.post(
                f"{admin_path}/shipments/{shipment}/deliver", headers=headers
            ).status_code
            == 200
        )
        current = client.get(path).json()
        assert current["aftercare"]["cancel_shipment_ids"] == [
            detail["shipments"][1]["id"]
        ]
        eligible = current["aftercare"]["return_units"]
        assert len(eligible) == 1
        assert eligible[0]["unit_id"] == unit and eligible[0]["change_of_mind"]
        request_body = {
            "unit_ids": [unit],
            "reason": "Size",
            "revision": current["revision"],
        }
        claim_headers = {**headers, "Idempotency-Key": "claim"}
        stale = client.post(
            f"{path}/returns",
            headers=claim_headers,
            json={**request_body, "revision": detail["revision"]},
        )
        assert (
            stale.status_code == 409
            and stale.json()["detail"]["code"] == "order_changed"
        )
        accepted = client.post(
            f"{path}/returns",
            headers=claim_headers,
            json=request_body,
        )
        assert accepted.status_code == 201, accepted.text
        assert (
            client.post(
                f"{path}/returns", headers=claim_headers, json=request_body
            ).json()
            == accepted.json()
        )
        aftercare = client.get(path).json()["aftercare"]
        assert not aftercare["return_units"]
        assert [
            (row["id"], row["unit_id"], row["status"])
            for row in aftercare["return_claims"]
        ] == [(accepted.json()["claim_ids"][0], unit, "requested")]
        duplicate = client.post(
            f"{path}/returns",
            headers={**headers, "Idempotency-Key": "other-claim"},
            json={"unit_ids": [unit], "reason": "Size"},
        )
        assert duplicate.status_code == 409
        claim_id = accepted.json()["claim_ids"][0]
        claim = f"{admin_path}/returns/{claim_id}"
        for action in ("approve", "receive", "settle"):
            updated = admin.post(
                claim,
                headers={**headers, "Idempotency-Key": action},
                json={
                    "action": action,
                    "condition": "saleable",
                    "verified_issue": "unused",
                    "reason": "Unused and intact",
                },
            )
            assert updated.status_code == 200, updated.text
        assert updated.json()["refund_minor"] == 6_500_125
    with Session(database_engine()) as db:
        refund = db.scalar(select(Refund).where(Refund.order_id == order_id))
        assert refund is not None and not refund.includes_delivery_fee
    rest = client.post(
        f"{path}/cancel",
        headers={**headers, "Idempotency-Key": "rest"},
        json={
            "revision": client.get(path).json()["revision"],
            "shipment_ids": [detail["shipments"][1]["id"]],
        },
    )
    assert rest.status_code == 200, rest.text
    # Nothing is left with the customer, but one parcel was delivered.
    assert not client.get(path).json()["cancelled"]


def test_cancelled_transfer_credits_destination_only_after_receipt(
    checkout_data: tuple[TestClient, str, list[int]],
) -> None:
    client, sku, stores = checkout_data
    pin, host_sku = measured_fit(sku, stores[0])
    engine = database_engine()
    with Session(engine) as db, db.begin():
        variant_id = db.scalar(select(Variant.id).where(Variant.sku == sku))
        assert variant_id is not None
        measured = db.get(Inventory, (stores[0], variant_id, "tested-attachment"))
        replacement = db.get(Inventory, (stores[0], variant_id, "replacement"))
        assert measured is not None and replacement is not None
        measured.store_id = stores[1]
        db.delete(replacement)
    body = pay_request(client, sku, 2, pickup_store_id=stores[0])
    paid = client.post(
        "/api/orders", headers={**headers, "Idempotency-Key": "transfer"}, json=body
    )
    order_id = UUID(paid.json()["order_id"])
    with Session(engine) as db, db.begin():
        assert (
            decide_capture(db, order_id, f"transfer-{sku}", 13_000_250, "VND") == "sale"
        )
    path = f"/api/orders/{order_id}"
    detail = client.get(path).json()
    transfer_id = detail["transfers"][0]["id"]
    action = f"/api/admin/orders/{order_id}/transfers/{transfer_id}"
    with TestClient(app, base_url=origin) as admin:
        staff_login(admin, None)
        assert admin.post(f"{action}/dispatch", headers=headers).status_code == 200
        detail = client.get(path).json()
        cancelled = client.post(
            f"{path}/cancel",
            headers={**headers, "Idempotency-Key": "cancel-transit"},
            json={"revision": detail["revision"]},
        )
        assert cancelled.json()["refund_minor"] == 13_000_250, cancelled.text
        assert {row["disposition"] for row in client.get(path).json()["units"]} == {
            "restored",
            "awaiting_receipt",
        }
        queue_path = f"/api/admin/pickup-queue/{stores[0]}"
        queue = admin.get(queue_path).json()["items"]
        assert [
            (row["step"], row["state"], row["quantity"])
            for row in queue
            if row["order_id"] == str(order_id)
        ] == [("receive", "awaiting_receipt", 1)]
        with TestClient(app, base_url=origin) as buyer:
            _, quote, _ = quote_mixed_workshop(
                (buyer, sku, stores), pin=pin, host_sku=host_sku
            )
            assert quote.status_code == 409, quote.text
            assert quote.json()["detail"]["code"] == "workshop_goods_unavailable"
        for _ in range(2):
            assert admin.post(f"{action}/receive", headers=headers).status_code == 200
        assert not any(
            row["order_id"] == str(order_id)
            for row in admin.get(queue_path).json()["items"]
        )
    with TestClient(app, base_url=origin) as buyer:
        _, quote, _ = quote_mixed_workshop(
            (buyer, sku, stores), pin=pin, host_sku=host_sku
        )
        assert quote.status_code == 201, quote.text
    detail = client.get(path).json()
    assert not detail["can_book"]
    assert {row["disposition"] for row in detail["units"]} == {"restored"}
    with Session(engine) as db:
        stocks = db.scalars(
            select(Inventory)
            .join(Variant, Variant.id == Inventory.variant_id)
            .where(Variant.sku == sku)
            .order_by(Inventory.store_id, Inventory.lot)
        ).all()
        assert [(row.store_id, row.lot, row.on_hand) for row in stocks] == [
            (stores[0], "tested-attachment", 1),
            (stores[0], "unverified", 1),
            (stores[1], "tested-attachment", 0),
            (stores[1], "unverified", 1),
        ]
        assert (
            db.scalar(
                select(OutboxJob.operation_key).where(
                    OutboxJob.order_id == order_id, OutboxJob.kind == "invite_pickup"
                )
            )
            is None
        )


def test_delivery_uses_frozen_weight_band_and_missing_weight_is_pickup_only(
    checkout_data: tuple[TestClient, str, list[int]],
) -> None:
    client, sku, stores = checkout_data
    engine = database_engine()
    with Session(engine) as db, db.begin():
        db.add(DeliveryLocality(code=sku))
        db.flush()
        db.add_all(
            [
                DeliveryCoverage(locality=sku, store_id=stores[0], lead_days=1),
                DeliveryCoverage(locality=sku, store_id=stores[1], lead_days=2),
            ]
        )
        db.add_all(
            [
                ShippingWeightBand(locality=sku, max_weight_grams=5000, fee_vnd=75_000),
                ShippingWeightBand(
                    locality=sku, max_weight_grams=10_000, fee_vnd=140_000
                ),
            ]
        )
    body = pay_request(
        client, sku, 2, delivery_locality=sku, delivery_address="Example address"
    )
    with Session(engine) as db:
        saved = db.get(Quote, UUID(str(body["quote_id"])))
        assert saved is not None
        offer = saved.snapshot["quote"]
        assert offer["shipping_weight_grams"] == 10_000
        assert offer["weight_band"] == {
            "max_weight_grams": 10_000,
            "fee_vnd": 140_000,
            "revision": 1,
        }
        assert offer["total_minor"] == 13_140_250
        assert len(offer["delivery_routes"]) == 2
    with Session(engine) as db, db.begin():
        db.get(DeliveryLocality, sku, with_for_update=True)
        band = db.get(ShippingWeightBand, (sku, 10_000), with_for_update=True)
        assert band is not None
        band.fee_vnd = 145_000
        band.revision += 1
    stale = client.post(
        "/api/orders", headers={**headers, "Idempotency-Key": "old-band"}, json=body
    )
    assert (
        stale.status_code == 409 and stale.json()["detail"]["code"] == "quote_changed"
    )
    with Session(engine) as db, db.begin():
        variant = db.scalar(select(Variant).where(Variant.sku == sku))
        assert variant is not None
        variant.weight_grams = None
        variant.revision += 1
    quote = {
        "checkout_id": body["checkout_id"],
        "revision": body["revision"],
        "locale": "vi",
    }
    delivery = client.post(
        "/api/quotes",
        headers=headers,
        json={
            **quote,
            "delivery_locality": sku,
            "delivery_address": "Example address",
        },
    )
    assert (
        delivery.status_code == 409
        and delivery.json()["detail"]["code"] == "delivery_weight_missing"
    )
    assert delivery.json()["detail"]["sku"] == sku
    pickup = client.post(
        "/api/quotes", headers=headers, json={**quote, "pickup_store_id": stores[0]}
    )
    assert pickup.status_code == 201 and pickup.json()["fee_minor"] == 0


def test_imported_delivery_weights_and_manual_weight_survive_rerun(
    checkout_data: tuple[TestClient, str, list[int]], tmp_path: Path
) -> None:
    client, locality, stores = checkout_data
    snapshot = tmp_path / "catalogue.json"
    # Isolate the imported rows from the shared catalogue and previous orders.
    records = {row["id"]: row for row in json.loads(catalogue_path.read_bytes())}
    known = "wahoo-rpm-cadence-sensor"
    unknown = "bontrager-handlebar-water-bottle-cage-clamp"
    bike = "specialized-chisel-comp"
    # These rows stay in the database, where the catalogue tests expect converted
    # prices only on the shop's own products.
    price = records[bike]["price"]
    records[bike]["price"] = {
        **price,
        "original_amount": price["vnd"],
        "original_currency": "VND",
        "converted": False,
        **dict.fromkeys(("rate_vnd_per_unit", "rate_date", "rate_source", "rate_type")),
    }
    snapshot.write_text(
        json.dumps(
            [
                {**records[slug], "id": f"{locality}-{slug}"}
                for slug in (known, unknown, bike)
            ]
        )
    )
    # Exercise equivalent units and reject qualified input without importing it.
    sensor = records[known]
    item = Item.model_validate(sensor)
    kilograms = {"kg": sensor["weight"]["g"] / 1000}
    assert sourced_weight_grams(item, {**sensor, "weight": kilograms}) == 7
    qualified = {**sensor["weight"], "qualifier": "from"}
    assert sourced_weight_grams(item, {**sensor, "weight": qualified}) is None

    prefix = f"TORI-{locality.upper()}-"
    known_sku = f"{prefix}{known.upper()}-1"
    unknown_sku = f"{prefix}{unknown.upper()}-1"
    bike_sku = f"{prefix}{bike.upper()}-3"
    other_size = f"{prefix}{bike.upper()}-4"
    no_figure = f"{prefix}{bike.upper()}-1"
    weights = tmp_path / "weights.csv"
    with (
        weights_path.open(newline="") as source,
        weights.open("w", newline="") as target,
    ):
        rows = csv.DictReader(source)
        assert rows.fieldnames is not None
        writer = csv.DictWriter(target, fieldnames=rows.fieldnames)
        writer.writeheader()
        for row in rows:
            sku = row["sku"].replace("TORI-", prefix, 1)
            if sku in (bike_sku, other_size, unknown_sku):
                writer.writerow({**row, "sku": sku})
    with Session(database_engine()) as db, db.begin():
        db.add(DeliveryLocality(code=locality))
        db.flush()
        db.add(DeliveryCoverage(locality=locality, store_id=stores[0], lead_days=1))
        db.add(
            ShippingWeightBand(
                locality=locality, max_weight_grams=15_000, fee_vnd=20_000
            )
        )
        assert seed_real_catalogue(db, snapshot) == 3

    def quote_delivery(sku: str) -> Any:
        with TestClient(app, base_url=origin) as guest:
            cart = guest.get("/api/cart").json()
            updated = guest.put(
                f"/api/cart/lines/{sku}",
                headers=headers,
                json={
                    "checkout_id": cart["checkout_id"],
                    "revision": cart["revision"],
                    "quantity": 1,
                },
            )
            assert updated.status_code == 200
            return guest.post(
                "/api/quotes",
                headers=headers,
                json={
                    "checkout_id": updated.json()["checkout_id"],
                    "revision": updated.json()["revision"],
                    "locale": "vi",
                    "delivery_locality": locality,
                    "delivery_address": "Example address",
                },
            )

    delivery = quote_delivery(known_sku)
    assert delivery.status_code == 201
    assert delivery.json()["shipping_weight_grams"] == 7
    unavailable = quote_delivery(unknown_sku)
    assert unavailable.status_code == 409
    assert unavailable.json()["detail"]["code"] == "delivery_weight_missing"

    pin, host_sku = measured_fit(bike_sku, stores[0])
    cart, fitted_quote, _ = quote_mixed_workshop(
        (client, bike_sku, stores), pin=pin, host_sku=host_sku
    )
    assert fitted_quote.status_code == 201, fitted_quote.text
    offer = fitted_quote.json()
    order_body = {
        "checkout_id": cart["checkout_id"],
        "revision": cart["revision"],
        "quote_id": offer["quote_id"],
        "email": "buyer@example.test",
        "name": "Buyer",
        "phone": "000123",
    }

    with Session(database_engine()) as db, db.begin():
        assert seed_real_catalogue(db, snapshot, weights) == 0
        variant = db.scalar(select(Variant).where(Variant.sku == bike_sku))
        evidence = db.get(HardwareFitEvidence, int(pin))
        assert variant is not None and evidence is not None
        assert variant.weight_grams == 12_800
        assert variant.revision == evidence.attachment_revision
    stale = client.post(
        "/api/orders",
        headers={**headers, "Idempotency-Key": "old-weight"},
        json=order_body,
    )
    assert stale.status_code == 409, stale.text
    assert stale.json()["detail"]["code"] == "quote_changed"
    refreshed = client.post(
        "/api/quotes",
        headers=headers,
        json={
            "checkout_id": cart["checkout_id"],
            "revision": cart["revision"],
            "locale": "vi",
            "pickup_store_id": stores[0],
            "pickup_slot_id": offer["pickup_slot_id"],
        },
    )
    assert refreshed.status_code == 201, refreshed.text
    paid = client.post(
        "/api/orders",
        headers={**headers, "Idempotency-Key": "new-weight"},
        json={**order_body, "quote_id": refreshed.json()["quote_id"]},
    )
    assert paid.status_code == 201, paid.text
    for sku, grams in ((bike_sku, 12_800), (unknown_sku, 37), (other_size, 12_800)):
        delivery = quote_delivery(sku)
        assert delivery.status_code == 201
        assert delivery.json()["shipping_weight_grams"] == grams
    missing = quote_delivery(no_figure)
    assert missing.status_code == 409
    assert missing.json()["detail"]["code"] == "delivery_weight_missing"
    assert missing.json()["detail"]["sku"] == no_figure
    choices = {
        row["sku"]: row["pickup_only"]
        for row in client.get(f"/api/products/{locality}-{bike}").json()["variants"]
    }
    assert not choices[bike_sku] and not choices[other_size] and choices[no_figure]

    with Session(database_engine()) as db, db.begin():
        variant = db.scalar(select(Variant).where(Variant.sku == bike_sku))
        assert variant is not None
        variant.weight_grams = 13_000
        db.flush()
        assert seed_real_catalogue(db, snapshot, weights) == 0
        product = db.get(Product, variant.product_id)
        assert product is not None
        sources = product.provenance["variant_weight_sources"]
        assert isinstance(sources, dict) and sources.keys() == {bike_sku, other_size}
        assert sources[other_size]["status"] == "model_figure"  # type: ignore[index,call-overload]
        assert sources[bike_sku] == {
            "status": "exact",
            "variant_size": "M",
            "finish": "Gloss Ion / Smoke Liquid Metal",
            "source_grams": 12_800,
            "applicable_size": "M",
            "url": "https://www.specialized.com/sg/en/chisel-comp/p/4221770",
            "access_date": "2026-12-16",
            "quoted_figure": "Weight 12.80 kg (28 lb, 3.5 oz) Weight Size MD",
            "source_level": "maker",
            "weight_basis": "bare",
        }
    assert quote_delivery(bike_sku).json()["shipping_weight_grams"] == 13_000

    for previous, expected in ((None, 7), (12, 12)):
        with Session(database_engine()) as db, db.begin():
            variant = db.scalar(select(Variant).where(Variant.sku == known_sku))
            assert variant is not None
            variant.weight_grams = previous
            db.flush()
            assert seed_real_catalogue(db, snapshot) == 0
        delivery = quote_delivery(known_sku)
        assert delivery.status_code == 201
        assert delivery.json()["shipping_weight_grams"] == expected


def test_service_only_checkout_races_for_last_workshop_capacity(
    checkout_data: tuple[TestClient, str, list[int]],
) -> None:
    client, _, stores = checkout_data
    with Session(database_engine()) as db, db.begin():
        previous = db.scalar(select(func.max(WorkshopDay.day)))
        today = database_time(db).astimezone(local_time).date()
        day = max(today, previous or today) + timedelta(days=3)
        db.add(WorkshopDay(store_id=stores[0], day=day, intervals=[[480, 1020]]))
    start = datetime.combine(day, datetime.min.time(), local_time)

    def quote_services(
        buyer: TestClient, services: list[tuple[str, int]]
    ) -> dict[str, Any]:
        cart = buyer.get("/api/cart").json()
        for service, minute in services:
            edited = buyer.post(
                "/api/cart/services",
                headers=headers,
                json={
                    "checkout_id": cart["checkout_id"],
                    "revision": cart["revision"],
                    "service": service,
                    "store_id": stores[0],
                    "starts_at": (start + timedelta(minutes=minute)).isoformat(),
                },
            )
            assert edited.status_code == 201, edited.text
            cart = edited.json()
        result = buyer.post(
            "/api/quotes",
            headers=headers,
            json={
                "checkout_id": cart["checkout_id"],
                "revision": cart["revision"],
                "locale": "vi",
            },
        )
        assert result.status_code == 201, result.text
        assert result.json()["allocations"] == []
        assert result.json()["fee_minor"] == 0
        return {
            "checkout_id": cart["checkout_id"],
            "revision": cart["revision"],
            "quote_id": result.json()["quote_id"],
            "email": "service@example.test",
            "name": "Buyer",
            "phone": "000123",
        }

    def pay_services(buyer: TestClient, body: dict[str, Any]) -> Any:
        return buyer.post(
            "/api/orders",
            headers={**headers, "Idempotency-Key": uuid4().hex},
            json=body,
        )

    initial = quote_services(
        client, [("build-check", 480), ("ride-ready", 570), ("fit-basics", 645)]
    )
    assert pay_services(client, initial).status_code == 201
    with (
        TestClient(app, base_url=origin) as first,
        TestClient(app, base_url=origin) as second,
    ):
        first_body = quote_services(first, [("quick-check", 690)])
        second_body = quote_services(second, [("quick-check", 720)])
        race = Barrier(2)

        def contender(buyer: TestClient, body: dict[str, Any]) -> int:
            race.wait(timeout=5)
            return int(pay_services(buyer, body).status_code)

        with ThreadPoolExecutor(max_workers=2) as pool:
            results = [
                pool.submit(contender, first, first_body),
                pool.submit(contender, second, second_body),
            ]
            assert sorted(result.result(timeout=10) for result in results) == [201, 409]


def measured_fit(sku: str, store: int) -> tuple[str, str]:
    host_sku = uuid4().hex
    with Session(database_engine()) as db, db.begin():
        attachment = db.scalar(select(Variant).where(Variant.sku == sku))
        assert attachment is not None
        product = Product(
            slug=host_sku, category="city", kind="part", lifecycle="active"
        )
        db.add(product)
        db.flush()
        host = Variant(
            product_id=product.id,
            options={},
            sku=host_sku,
            price_vnd=100_000,
            weight_grams=500,
        )
        db.add(host)
        db.flush()
        db.add_all(
            [
                Inventory(
                    store_id=store, variant_id=host.id, lot="tested-host", on_hand=2
                ),
                Inventory(
                    store_id=store,
                    variant_id=attachment.id,
                    lot="tested-attachment",
                    on_hand=1,
                ),
                Inventory(
                    store_id=store,
                    variant_id=attachment.id,
                    lot="replacement",
                    on_hand=3,
                ),
            ]
        )
        source = {
            "kind": "measurement",
            "reference": "Workshop fixture",
            "recorded_on": "2026-12-15",
        }
        evidence = HardwareFitEvidence(
            host_variant_id=host.id,
            attachment_variant_id=attachment.id,
            host_revision=host.revision,
            attachment_revision=attachment.revision,
            host_lot="tested-host",
            attachment_lot="tested-attachment",
            interface="handlebar_clamp",
            evidence={
                "dimensions": {
                    "kind": "clamp",
                    "diameter": {"value": "25.4", "unit": "mm"},
                    "minimum": {"value": "25.4", "unit": "mm"},
                    "maximum": {"value": "31.8", "unit": "mm"},
                },
                "host_source": source,
                "attachment_source": source,
                "installation_source": source,
            },
        )
        db.add(evidence)
        db.flush()
        return str(evidence.id), host_sku


def quote_mixed_workshop(
    checkout_data: tuple[TestClient, str, list[int]],
    *,
    pin: str | None = None,
    host_sku: str | None = None,
    quantity: int = 1,
    delivery: bool = False,
) -> tuple[dict[str, Any], HTTPResponse, datetime]:
    client, sku, stores = checkout_data
    with Session(database_engine()) as db, db.begin():
        today = database_time(db).astimezone(local_time).date()
        day = max(
            today, db.scalar(select(func.max(WorkshopDay.day))) or today
        ) + timedelta(days=3)
        db.add(WorkshopDay(store_id=stores[0], day=day, intervals=[[480, 1020]]))
        start = datetime.combine(day, datetime.min.time(), local_time) + timedelta(
            hours=8
        )
        slot = PickupSlot(
            store_id=stores[0],
            starts_at=start + timedelta(hours=1),
            ends_at=start + timedelta(hours=2),
            capacity=1,
        )
        db.add(slot)
        db.flush()
        slot_id = slot.id
        if delivery:
            db.add(DeliveryLocality(code=sku))
            db.flush()
            db.add_all(
                [
                    ShippingWeightBand(
                        locality=sku, max_weight_grams=20_000, fee_vnd=150_000
                    ),
                    DeliveryCoverage(locality=sku, store_id=stores[0], lead_days=7),
                    DeliveryCoverage(locality=sku, store_id=stores[1], lead_days=1),
                ]
            )
    cart = client.get("/api/cart").json()
    cart = client.put(
        f"/api/cart/lines/{sku}",
        headers=headers,
        json={
            "checkout_id": cart["checkout_id"],
            "revision": cart["revision"],
            "quantity": quantity,
        },
    ).json()
    if host_sku is not None:
        cart = client.put(
            f"/api/cart/lines/{host_sku}",
            headers=headers,
            json={
                "checkout_id": cart["checkout_id"],
                "revision": cart["revision"],
                "quantity": 1,
            },
        ).json()
    edited = client.post(
        "/api/cart/services",
        headers=headers,
        json={
            "checkout_id": cart["checkout_id"],
            "revision": cart["revision"],
            "service": "quick-check",
            "store_id": stores[0],
            "starts_at": start.isoformat(),
            "goods_skus": [sku, host_sku] if host_sku is not None else [sku],
            "fit_pin": pin,
        },
    )
    assert edited.status_code == 201, edited.text
    cart = edited.json()
    quote = client.post(
        "/api/quotes",
        headers=headers,
        json={
            "checkout_id": cart["checkout_id"],
            "revision": cart["revision"],
            "locale": "vi",
            **(
                {"delivery_locality": sku, "delivery_address": "Example address"}
                if delivery
                else {"pickup_store_id": stores[0], "pickup_slot_id": slot_id}
            ),
        },
    )
    return cart, quote, start


def test_delivery_uses_the_store_doing_the_workshop_service(
    checkout_data: tuple[TestClient, str, list[int]],
) -> None:
    _, _, stores = checkout_data
    _, quote, _ = quote_mixed_workshop(checkout_data, delivery=True)
    assert quote.status_code == 201, quote.text
    assert [row["store_id"] for row in quote.json()["allocations"]] == [stores[0]]
    assert [row["store_id"] for row in quote.json()["delivery_routes"]] == [stores[0]]


def test_untrusted_fit_pin_cannot_be_quoted_but_goods_can_sell_loose(
    checkout_data: tuple[TestClient, str, list[int]],
) -> None:
    client, _, stores = checkout_data
    cart, quote, _ = quote_mixed_workshop(checkout_data, pin="untrusted")
    assert quote.status_code == 409
    assert quote.json()["detail"]["code"] == "workshop_fit_unavailable"
    removed = client.request(
        "DELETE",
        f"/api/cart/services/{cart['services'][0]['id']}",
        headers=headers,
        json={"checkout_id": cart["checkout_id"], "revision": cart["revision"]},
    )
    assert removed.status_code == 200, removed.text
    cart = removed.json()
    quote = client.post(
        "/api/quotes",
        headers=headers,
        json={
            "checkout_id": cart["checkout_id"],
            "revision": cart["revision"],
            "locale": "vi",
            "pickup_store_id": stores[0],
            "pickup_slot_id": pickup_slot(stores[0]),
        },
    )
    assert quote.status_code == 201, quote.text


def pay_mixed_workshop(
    checkout_data: tuple[TestClient, str, list[int]],
    *,
    accessory: bool = False,
    pin: str | None = None,
    host_sku: str | None = None,
    delivery: bool = False,
    quantity: int = 1,
) -> tuple[UUID, datetime, int]:
    client, _, _ = checkout_data
    cart, quote, start = quote_mixed_workshop(
        checkout_data, pin=pin, host_sku=host_sku, delivery=delivery, quantity=quantity
    )
    assert quote.status_code == 201, quote.text
    body = {
        "checkout_id": cart["checkout_id"],
        "revision": cart["revision"],
        "quote_id": quote.json()["quote_id"],
        "email": "service@example.test",
        "name": "Buyer",
        "phone": "000123",
    }
    pay_headers = {**headers, "Idempotency-Key": uuid4().hex}
    terms = quote.json()["services"][0]["fitted_return_terms"]
    if accessory:
        assert terms is not None
        missing = client.post("/api/orders", headers=pay_headers, json=body)
        assert missing.json()["detail"]["code"] == "fitted_return_terms_required"
        body["fitted_return_terms_revision"] = terms["revision"]
    else:
        assert terms is None
    paid = client.post("/api/orders", headers=pay_headers, json=body)
    assert paid.status_code == 201, paid.text
    order_id = UUID(paid.json()["order_id"])
    return order_id, start, int(quote.json()["total_minor"])


def test_fitted_buyers_race_for_last_compatible_lot(
    checkout_data: tuple[TestClient, str, list[int]],
) -> None:
    first, sku, stores = checkout_data
    pin, host_sku = measured_fit(sku, stores[0])
    both = Barrier(2)

    def pay(client: TestClient, body: dict[str, Any]) -> HTTPResponse:
        both.wait(timeout=5)
        response: HTTPResponse = client.post(
            "/api/orders",
            headers={**headers, "Idempotency-Key": uuid4().hex},
            json=body,
        )
        return response

    with (
        TestClient(app, base_url=origin) as second,
        ThreadPoolExecutor(max_workers=2) as pool,
    ):
        requests = []
        for client in (first, second):
            cart, quote, _ = quote_mixed_workshop(
                (client, sku, stores), pin=pin, host_sku=host_sku
            )
            assert quote.status_code == 201, quote.text
            requests.append(
                (
                    client,
                    {
                        "checkout_id": cart["checkout_id"],
                        "revision": cart["revision"],
                        "quote_id": quote.json()["quote_id"],
                        "email": "service@example.test",
                        "name": "Buyer",
                        "phone": "000123",
                    },
                )
            )
        results = [pool.submit(pay, client, body) for client, body in requests]
        winner, loser = sorted(
            (result.result(timeout=10) for result in results),
            key=lambda response: response.status_code,
        )
        assert winner.status_code == 201, winner.text
        assert loser.status_code == 409, loser.text
        assert loser.json()["detail"]["code"] == "workshop_goods_unavailable"

    with TestClient(app, base_url=origin) as buyer:
        loose_body = pay_request(
            buyer,
            sku,
            1,
            pickup_store_id=stores[0],
            pickup_slot_id=pickup_slot(stores[0]),
        )
        loose = buyer.post(
            "/api/orders",
            headers={**headers, "Idempotency-Key": uuid4().hex},
            json=loose_body,
        )
        assert loose.status_code == 201, loose.text
    with Session(database_engine()) as db:
        lots = dict(
            db.execute(
                select(OrderLine.order_id, OrderUnit.lot)
                .join(OrderUnit, OrderUnit.line_id == OrderLine.id)
                .where(OrderLine.sku == sku)
            )
            .tuples()
            .all()
        )
        assert lots == {
            UUID(winner.json()["order_id"]): "tested-attachment",
            UUID(loose.json()["order_id"]): "replacement",
        }


def test_pinned_order_keeps_its_lot_when_another_buyer_takes_from_it(
    checkout_data: tuple[TestClient, str, list[int]],
) -> None:
    client, sku, stores = checkout_data
    pin, host_sku = measured_fit(sku, stores[0])
    with Session(database_engine()) as db, db.begin():
        variant_id = db.scalar(select(Variant.id).where(Variant.sku == sku))
        for lot, pieces in {"replacement": 1, "tested-attachment": 2}.items():
            stock = db.get(Inventory, (stores[0], variant_id, lot))
            assert stock is not None
            stock.on_hand = pieces
    # One piece for the workshop from the pinned lot, one loose from "replacement".
    cart, quote, _ = quote_mixed_workshop(
        checkout_data, pin=pin, host_sku=host_sku, quantity=2
    )
    assert quote.status_code == 201, quote.text
    with TestClient(app, base_url=origin) as other:
        loose_body = pay_request(
            other,
            sku,
            2,
            pickup_store_id=stores[0],
            pickup_slot_id=pickup_slot(stores[0]),
        )
        loose = other.post(
            "/api/orders",
            headers={**headers, "Idempotency-Key": "loose"},
            json=loose_body,
        )
    assert loose.status_code == 201, loose.text
    pinned = client.post(
        "/api/orders",
        headers={**headers, "Idempotency-Key": "pinned"},
        json={
            "checkout_id": cart["checkout_id"],
            "revision": cart["revision"],
            "quote_id": quote.json()["quote_id"],
            "email": "service@example.test",
            "name": "Buyer",
            "phone": "000123",
        },
    )
    assert pinned.status_code == 201, pinned.text

    with Session(database_engine()) as db:

        def lots(order: HTTPResponse) -> list[str]:
            return sorted(
                db.scalars(
                    select(OrderUnit.lot)
                    .join(OrderLine)
                    .where(
                        OrderLine.order_id == UUID(order.json()["order_id"]),
                        OrderLine.sku == sku,
                    )
                )
            )

        assert lots(loose) == ["replacement", "tested-attachment"]
        assert lots(pinned) == ["tested-attachment", "unverified"]
        fitted = db.scalars(
            select(OrderUnit.lot)
            .join(BookingUnit, BookingUnit.unit_id == OrderUnit.id)
            .join(OrderLine, OrderLine.id == OrderUnit.line_id)
            .where(OrderLine.sku == sku)
        )
        assert list(fitted) == ["tested-attachment"]


@pytest.mark.parametrize(
    "scenario",
    ["valid", "withdrawn", "stale", "mismatched", "equal", "expired", "goods_missing"],
)
def test_mixed_capture_rechecks_workshop_requirements(
    checkout_data: tuple[TestClient, str, list[int]],
    monkeypatch: pytest.MonkeyPatch,
    scenario: str,
) -> None:
    _, sku, stores = checkout_data
    pin, host_sku = measured_fit(sku, stores[0])
    order_id, start, amount = pay_mixed_workshop(
        checkout_data, pin=pin, host_sku=host_sku
    )
    with Session(database_engine()) as db:
        assert (
            db.scalar(
                select(OutboxJob).where(
                    OutboxJob.order_id == order_id,
                    OutboxJob.kind == workshop_reminder_mail_kind,
                )
            )
            is None
        )
    with Session(database_engine()) as db, db.begin():
        evidence = db.get(HardwareFitEvidence, int(pin))
        assert evidence is not None
        if scenario == "withdrawn":
            evidence.withdrawn_at = database_time(db)
        if scenario == "stale":
            variant = db.get(Variant, evidence.attachment_variant_id)
            assert variant is not None
            variant.revision += 1
        if scenario == "mismatched":
            unit = db.scalar(
                select(OrderUnit)
                .join(OrderLine)
                .where(
                    OrderLine.order_id == order_id,
                    OrderLine.sku == sku,
                )
            )
            assert unit is not None
            unit.lot = "replacement"
    if scenario == "equal":
        monkeypatch.setattr("tori.orders.database_time", lambda db: start)
    if scenario == "expired":
        make_overdue(order_id)
    if scenario == "goods_missing":
        with Session(database_engine()) as db, db.begin():
            db.execute(
                text(
                    "UPDATE order_units SET disposition = 'cancelled' WHERE id IN (SELECT unit_id FROM booking_units JOIN bookings ON bookings.id = booking_units.booking_id WHERE order_id = :order)"
                ),
                {"order": order_id},
            )
    intent = uuid4().hex

    def capture() -> str:
        with Session(database_engine()) as db, db.begin():
            return decide_capture(db, order_id, intent, amount, "VND")

    if scenario == "expired":
        with ThreadPoolExecutor(max_workers=2) as pool:
            sweep = pool.submit(expire_due, database_engine())
            result = pool.submit(capture).result(timeout=10)
            sweep.result(timeout=10)
    else:
        result = capture()
    assert result == ("sale" if scenario in ("valid", "expired") else "reversal")
    assert capture() == result
    with Session(database_engine()) as db:
        booking = db.scalar(select(Booking).where(Booking.order_id == order_id))
        assert booking is not None
        assert booking.state == ("booked" if result == "sale" else "expired")
        reminders = db.scalars(
            select(OutboxJob).where(
                OutboxJob.order_id == order_id,
                OutboxJob.kind == workshop_reminder_mail_kind,
            )
        ).all()
        if result == "sale":
            (reminder,) = reminders
            assert reminder.next_run_at == start - timedelta(days=1)
            assert "service@example.test" not in repr(reminder.payload)
            message = visit_reminder_message(db, reminder, origin)
            assert message is not None and message.recipient == "service@example.test"
            assert message.link == f"{origin}/workshop/bookings/{booking.id}"
        else:
            assert not reminders
        appointment = db.get(Appointment, order_id)
        assert appointment is not None
        assert appointment.state == ("booked" if result == "sale" else "released")
        refund = db.scalar(select(Refund).where(Refund.intent_id == intent))
        assert (refund.amount_minor if refund else 0) == (
            amount if result == "reversal" else 0
        )


@pytest.mark.parametrize(
    "first",
    [
        "withdrawal",
        "capture",
        "after_start",
        "checked_in",
        "checked_in_fitted",
        "completed_pickup",
        "completed_dispatch",
    ],
)
def test_withdrawal_races_issued_capture_and_fences_only_fitted_goods(
    checkout_data: tuple[TestClient, str, list[int]],
    stripe_fake: FakeStripe,
    monkeypatch: pytest.MonkeyPatch,
    first: str,
) -> None:
    buyer, sku, stores = checkout_data
    pin, host_sku = measured_fit(sku, stores[0])
    delivery = first == "completed_dispatch"
    order_id, starts_at, amount = pay_mixed_workshop(
        checkout_data, pin=pin, host_sku=host_sku, delivery=delivery
    )
    engine = database_engine()
    payment_tick(engine, stripe_fake)
    session = stripe_fake.find(order_id)
    assert session is not None
    session_path = f"/api/orders/{order_id}/session"
    assert buyer.get(session_path).json() == {
        "state": "open",
        "client_secret": session.client_secret,
    }
    with Session(engine) as db:
        booking_id = db.scalar(select(Booking.id).where(Booking.order_id == order_id))
        assert booking_id is not None
    booking_path = f"/api/bookings/{booking_id}"
    staff_path = f"/api/admin/bookings/{booking_id}"
    withdrawal_path = f"/api/admin/fit-rules/{pin}/withdraw"
    withdrawal_body = {"reason": "Measurement contradicted on reinspection"}
    intent = f"intent-{sku}"
    first_locked, second_started, finish_first = Event(), Event(), Event()

    def capture(*, pause: bool = False) -> str:
        if first == "withdrawal":
            second_started.set()
        with Session(engine) as db, db.begin():
            decision = decide_capture(db, order_id, intent, amount, "VND")
            if pause:
                first_locked.set()
                assert finish_first.wait(timeout=10)
            return decision

    def pause_withdrawal(db: Session) -> datetime:
        first_locked.set()
        assert finish_first.wait(timeout=10)
        return database_time(db)

    with TestClient(app, base_url=origin, client=(uuid4().hex, 50000)) as admin:
        staff_login(admin, None)
        assert (
            buyer.post(
                withdrawal_path, headers=headers, json=withdrawal_body
            ).status_code
            == 403
        )

        def withdraw() -> HTTPResponse:
            if first == "capture":
                second_started.set()
            response = admin.post(
                withdrawal_path, headers=headers, json=withdrawal_body
            )
            assert isinstance(response, HTTPResponse)
            return response

        if first == "after_start":
            assert capture() == "sale"
            monkeypatch.setattr(
                "tori.booking_api.database_time",
                lambda db: starts_at + timedelta(minutes=16),
            )
            withdrawn = withdraw()
            result = "sale"
        elif first in ("checked_in", "checked_in_fitted") or first.startswith(
            "completed_"
        ):
            assert capture() == "sale"
            booking_data = buyer.get(booking_path).json()
            checked_in = admin.post(
                f"{staff_path}/check-in",
                headers=headers,
                json={"revision": booking_data["revision"]},
            )
            assert checked_in.status_code == 200, checked_in.text
            if first.startswith("completed_"):
                completed = admin.post(
                    f"{staff_path}/complete",
                    headers=headers,
                    json={
                        "revision": checked_in.json()["revision"],
                        "fitted_unit_ids": booking_data["unit_ids"],
                    },
                )
                assert completed.status_code == 200, completed.text
            withdrawn = withdraw()
            result = "sale"
        else:
            if first == "withdrawal":
                monkeypatch.setattr(
                    "tori.fit_withdrawal.database_time", pause_withdrawal
                )
            with ThreadPoolExecutor(max_workers=2) as pool:
                if first == "withdrawal":
                    withdrawal_future = pool.submit(withdraw)
                    assert first_locked.wait(timeout=10)
                    capture_future = pool.submit(capture)
                else:
                    capture_future = pool.submit(capture, pause=True)
                    assert first_locked.wait(timeout=10)
                    withdrawal_future = pool.submit(withdraw)
                assert second_started.wait(timeout=10)
                finish_first.set()
                withdrawn = withdrawal_future.result(timeout=10)
                result = capture_future.result(timeout=10)
        assert withdrawn.status_code == 200, withdrawn.text
        assert withdraw().json() == withdrawn.json()
        assert capture() == result == ("reversal" if first == "withdrawal" else "sale")
        with Session(engine) as db:
            assert (
                db.scalar(
                    select(func.count())
                    .select_from(OutboxJob)
                    .where(
                        OutboxJob.order_id == order_id,
                        OutboxJob.kind == "notify_fit_withdrawal",
                    )
                )
                == 1
            )
        if first == "withdrawal":
            assert buyer.get(session_path).json() == {
                "state": "closed",
                "client_secret": None,
            }
            detail = buyer.get(f"/api/orders/{order_id}").json()
            assert detail["appointment"]["state"] == "released"
            assert [refund["amount_minor"] for refund in detail["refunds"]] == [amount]
            assert buyer.get(booking_path).json()["state"] == "expired"
        else:
            booking_data = buyer.get(booking_path).json()
            revision = {"revision": booking_data["revision"]}
            assert booking_data["fit_notice"]["resolution"] is None
            if first in ("capture", "after_start", "checked_in", "checked_in_fitted"):
                blocked = admin.post(
                    f"{staff_path}/check-in", headers=headers, json=revision
                )
                assert blocked.json()["detail"]["code"] == "fit_withdrawal_unresolved"
            fulfilment_path = f"/api/admin/orders/{order_id}/collect"
            fulfilment_body: dict[str, str] | None = None
            if delivery:
                shipment = buyer.get(f"/api/orders/{order_id}").json()["shipments"][0]
                fulfilment_path = (
                    f"/api/admin/orders/{order_id}/shipments/{shipment['id']}/dispatch"
                )
                fulfilment_body = {"tracking": "LOCAL-1"}
            blocked = admin.post(fulfilment_path, headers=headers, json=fulfilment_body)
            assert blocked.status_code == 409, blocked.text
            assert blocked.json()["detail"]["code"] == "fit_withdrawal_unresolved"
            if first.startswith("completed_"):
                with TestClient(app, base_url=origin) as loose:
                    body = pay_request(
                        loose,
                        host_sku,
                        1,
                        **(
                            {
                                "delivery_locality": sku,
                                "delivery_address": "Example address",
                            }
                            if delivery
                            else {
                                "pickup_store_id": stores[0],
                                "pickup_slot_id": pickup_slot(stores[0]),
                            }
                        ),
                    )
                    paid = loose.post(
                        "/api/orders",
                        headers={**headers, "Idempotency-Key": sku},
                        json=body,
                    )
                    assert paid.status_code == 201, paid.text
                    loose_id = UUID(paid.json()["order_id"])
                    with Session(engine) as db, db.begin():
                        order = db.get(Order, loose_id)
                        assert order is not None
                        assert (
                            decide_capture(
                                db, loose_id, f"loose-{sku}", order.total_minor, "VND"
                            )
                            == "sale"
                        )
                    loose_path = f"/api/admin/orders/{loose_id}/collect"
                    if delivery:
                        shipment = loose.get(f"/api/orders/{loose_id}").json()[
                            "shipments"
                        ][0]
                        loose_path = f"/api/admin/orders/{loose_id}/shipments/{shipment['id']}/dispatch"
                    released = admin.post(
                        loose_path, headers=headers, json=fulfilment_body
                    )
                    assert released.status_code == 200, released.text
            if first == "checked_in_fitted":
                assert booking_data["state"] == "checked_in"
                assert booking_data["fitted_unit_ids"] == []
                fitted_id = booking_data["unit_ids"][0]
                assert len(booking_data["unit_ids"]) == 2
                halt_reason = "Stopped after fitting one unit"
                invalid = admin.post(
                    f"{staff_path}/record-fit-remedy",
                    headers=headers,
                    json={
                        **revision,
                        "reason": halt_reason,
                        "fitted_unit_ids": [str(uuid4())],
                    },
                )
                assert invalid.status_code == 409, invalid.text
                assert invalid.json()["detail"]["code"] == "fitted_units_not_in_booking"
                halted = admin.post(
                    f"{staff_path}/record-fit-remedy",
                    headers=headers,
                    json={
                        **revision,
                        "reason": halt_reason,
                        "fitted_unit_ids": [fitted_id],
                    },
                )
                assert halted.status_code == 200, halted.text
                assert halted.json()["state"] == "cancelled_by_shop"
                assert halted.json()["completed_at"] is None
                assert halted.json()["refund_minor"] == booking_data["net_minor"]
                assert halted.json()["fitted_unit_ids"] == [fitted_id]
                assert halted.json()["fit_notice"]["resolution"] is None
                attestation = halted.json()["fit_notice"]["staff_attestation"]
                assert attestation["kind"] == "fitting_halted"
                assert attestation["reason"] == halt_reason
                assert attestation["actor_id"] and attestation["recorded_at"]
                booking_data = buyer.get(booking_path).json()
                assert "actor_id" not in booking_data["fit_notice"]["staff_attestation"]
                assert booking_data["fitted_unit_ids"] == [fitted_id]
                assert [
                    refund["amount_minor"]
                    for refund in buyer.get(f"/api/orders/{order_id}").json()["refunds"]
                ] == [booking_data["net_minor"]]
                revision = {"revision": booking_data["revision"]}
                still_blocked = admin.post(fulfilment_path, headers=headers)
                assert still_blocked.status_code == 409, still_blocked.text
                assert (
                    still_blocked.json()["detail"]["code"]
                    == "fit_withdrawal_unresolved"
                )
            if first in ("capture", "after_start", "checked_in"):
                premature = admin.post(
                    f"{staff_path}/record-fit-remedy",
                    headers=headers,
                    json={**revision, "reason": "No inspection yet"},
                )
                assert premature.json()["detail"]["code"] == "fit_remedy_not_verified"
                expected_refund = booking_data["net_minor"]
                if first == "checked_in":
                    contradictory = admin.post(
                        f"{staff_path}/record-fit-remedy",
                        headers=headers,
                        json={
                            **revision,
                            "reason": "No installation was performed",
                            "confirmed_not_fitted": True,
                            "fitted_unit_ids": booking_data["unit_ids"],
                        },
                    )
                    assert contradictory.status_code == 409, contradictory.text
                    assert contradictory.json()["detail"]["code"] == (
                        "fit_remedy_contradictory"
                    )
                    assert buyer.get(booking_path).json() == booking_data
                    assert buyer.get(f"/api/orders/{order_id}").json()["refunds"] == []
                    unsafe = buyer.post(
                        f"{booking_path}/accept-loose", headers=headers, json=revision
                    )
                    assert unsafe.status_code == 409, unsafe.text
                    assert unsafe.json()["detail"]["code"] == "fit_inspection_required"
                    still_blocked = admin.post(fulfilment_path, headers=headers)
                    assert still_blocked.status_code == 409, still_blocked.text
                    assert still_blocked.json()["detail"]["code"] == (
                        "fit_withdrawal_unresolved"
                    )
                if first in ("after_start", "checked_in"):
                    halt_reason = "Inspected, no installation was performed"
                    halted = admin.post(
                        f"{staff_path}/record-fit-remedy",
                        headers=headers,
                        json={
                            **revision,
                            "reason": halt_reason,
                            "confirmed_not_fitted": True,
                        },
                    )
                    assert halted.status_code == 200, halted.text
                    assert halted.json()["state"] == "cancelled_by_shop"
                    assert halted.json()["refund_minor"] == expected_refund
                    assert halted.json()["fit_notice"]["resolution"] is None
                    attestation = halted.json()["fit_notice"]["staff_attestation"]
                    assert attestation["kind"] == "confirmed_not_fitted"
                    assert attestation["reason"] == halt_reason
                    assert attestation["actor_id"] and attestation["recorded_at"]
                    still_blocked = admin.post(fulfilment_path, headers=headers)
                    assert still_blocked.json()["detail"]["code"] == (
                        "fit_withdrawal_unresolved"
                    )
                    revision = {"revision": halted.json()["revision"]}
                    expected_refund = 0
                if first == "after_start":
                    grant_token = secrets.token_urlsafe(32)
                    with Session(engine) as db, db.begin():
                        db.add(
                            OrderAccessGrant(
                                token_hash=token_hash(grant_token),
                                order_id=order_id,
                                expires_at=database_time(db) + timedelta(hours=2),
                            )
                        )
                        refunds_before = len(
                            db.scalars(
                                select(Refund.id).where(Refund.order_id == order_id)
                            ).all()
                        )
                    with TestClient(
                        app,
                        base_url=origin,
                        client=(f"grant-{sku}", 5000),
                        cookies={grant_cookie: grant_token},
                    ) as grant_client:
                        assert grant_client.get(booking_path).status_code == 200
                        denied_loose = grant_client.post(
                            f"{booking_path}/accept-loose",
                            headers=headers,
                            json=revision,
                        )
                        assert denied_loose.status_code == 401, denied_loose.text
                        assert denied_loose.json()["detail"] == {
                            "code": "customer_session_required"
                        }
                    with Session(engine) as db:
                        notice = db.get_one(FitNotice, booking_id)
                        assert notice.resolution is None
                        assert (
                            len(
                                db.scalars(
                                    select(Refund.id).where(Refund.order_id == order_id)
                                ).all()
                            )
                            == refunds_before
                        )
                resolved = buyer.post(
                    f"{booking_path}/accept-loose", headers=headers, json=revision
                )
                assert resolved.status_code == 200, resolved.text
                assert resolved.json()["refund_minor"] == expected_refund
                if first in ("after_start", "checked_in"):
                    assert resolved.json()["reason"] == halt_reason
                    # The customer reads the same record without the staff account id.
                    shown = resolved.json()["fit_notice"]["staff_attestation"]
                    assert {**shown, "actor_id": attestation["actor_id"]} == attestation
                    assert "actor_id" not in shown
                assert (
                    resolved.json()["fit_notice"]["resolution"]["kind"]
                    == "loose_consent"
                )
            else:
                unsafe = buyer.post(
                    f"{booking_path}/accept-loose", headers=headers, json=revision
                )
                assert unsafe.json()["detail"]["code"] == "fit_inspection_required"
                for flags in (
                    {},
                    {"confirmed_not_fitted": True},
                    {"confirmed_not_fitted": True, "confirmed_safe_clearance": True},
                ):
                    rejected = admin.post(
                        f"{staff_path}/record-fit-remedy",
                        headers=headers,
                        json={**revision, "reason": "Inspection recorded", **flags},
                    )
                    assert rejected.status_code in (409, 422), rejected.text
                resolved = admin.post(
                    f"{staff_path}/record-fit-remedy",
                    headers=headers,
                    json={
                        **revision,
                        "reason": "Inspected the mounted pair and verified safe clearance",
                        "confirmed_safe_clearance": True,
                    },
                )
                assert resolved.status_code == 200, resolved.text
                assert (
                    resolved.json()["fit_notice"]["resolution"]["kind"]
                    == "inspection_and_clearance"
                )
                assert resolved.json()["refund_minor"] == 0
                if first == "checked_in_fitted":
                    assert resolved.json()["fitted_unit_ids"] == [fitted_id]
                    assert (
                        resolved.json()["fit_notice"]["staff_attestation"]
                        == attestation
                    )
            released = admin.post(
                fulfilment_path, headers=headers, json=fulfilment_body
            )
            assert released.status_code == 200, released.text
            assert "notify_fit_withdrawal" not in purposes(order_id)

    if first == "withdrawal":
        with TestClient(app, base_url=origin) as loose:
            body = pay_request(
                loose,
                host_sku,
                1,
                pickup_store_id=stores[0],
                pickup_slot_id=pickup_slot(stores[0]),
            )
            paid = loose.post(
                "/api/orders", headers={**headers, "Idempotency-Key": sku}, json=body
            )
            assert paid.status_code == 201, paid.text
            loose_id = UUID(paid.json()["order_id"])
            with Session(engine) as db, db.begin():
                order = db.get(Order, loose_id)
                assert order is not None
                assert (
                    db.scalar(
                        select(OrderUnit.lot)
                        .join(OrderLine)
                        .where(OrderLine.order_id == loose_id)
                    )
                    == "tested-host"
                )
                assert (
                    decide_capture(
                        db, loose_id, f"loose-{sku}", order.total_minor, "VND"
                    )
                    == "sale"
                )


@pytest.mark.parametrize("state", ["no_show", "completed"])
def test_loose_consent_preserves_settled_service(
    checkout_data: tuple[TestClient, str, list[int]],
    monkeypatch: pytest.MonkeyPatch,
    state: str,
) -> None:
    buyer, sku, stores = checkout_data
    pin, host_sku = measured_fit(sku, stores[0])
    order_id, start, amount = pay_mixed_workshop(
        checkout_data, pin=pin, host_sku=host_sku
    )
    with Session(database_engine()) as db, db.begin():
        assert decide_capture(db, order_id, uuid4().hex, amount, "VND") == "sale"
        booking_id = db.scalar(select(Booking.id).where(Booking.order_id == order_id))
    buyer_path = f"/api/bookings/{booking_id}"
    staff_path = f"/api/admin/bookings/{booking_id}"
    with TestClient(app, base_url=origin, client=(uuid4().hex, 50000)) as admin:
        staff_login(admin, None)
        revision = buyer.get(buyer_path).json()["revision"]
        if state == "no_show":
            monkeypatch.setattr(
                "tori.booking_api.database_time",
                lambda db: start + timedelta(minutes=16),
            )
            settled = admin.post(
                f"{staff_path}/no-show",
                headers=headers,
                json={"revision": revision, "reason": "Customer did not arrive"},
            )
        else:
            arrived = admin.post(
                f"{staff_path}/check-in", headers=headers, json={"revision": revision}
            )
            assert arrived.status_code == 200, arrived.text
            settled = admin.post(
                f"{staff_path}/complete",
                headers=headers,
                json={
                    "revision": arrived.json()["revision"],
                    "reason": "Quick Check performed without fitting",
                },
            )
        assert settled.status_code == 200, settled.text
        refund = settled.json()["refund_minor"]
        assert refund == (133_000 if state == "no_show" else 0)
        withdrawn = admin.post(
            f"/api/admin/fit-rules/{pin}/withdraw",
            headers=headers,
            json={"reason": "Withdrawn measurement"},
        )
        assert withdrawn.status_code == 200, withdrawn.text
        accepted = buyer.post(
            f"{buyer_path}/accept-loose",
            headers=headers,
            json={"revision": buyer.get(buyer_path).json()["revision"]},
        )
        assert accepted.status_code == 200, accepted.text
        assert accepted.json()["state"] == state
        assert accepted.json()["reason"] == settled.json()["reason"]
        assert accepted.json()["refund_minor"] == 0
        assert accepted.json()["fit_notice"]["resolution"]["kind"] == "loose_consent"
        assert "actor_id" not in accepted.text
    with Session(database_engine()) as db:
        assert (
            db.scalar(
                select(func.sum(Refund.amount_minor)).where(
                    Refund.booking_id == booking_id
                )
            )
            or 0
        ) == refund


def test_legacy_fit_withdrawal_upgrade_and_replay(
    checkout_data: tuple[TestClient, str, list[int]],
) -> None:
    buyer, sku, stores = checkout_data
    pin, host_sku = measured_fit(sku, stores[0])
    order_id, _, amount = pay_mixed_workshop(checkout_data, pin=pin, host_sku=host_sku)
    engine = database_engine()
    with Session(engine) as db, db.begin():
        assert decide_capture(db, order_id, uuid4().hex, amount, "VND") == "sale"
        booking_id = db.scalar(select(Booking.id).where(Booking.order_id == order_id))
        stock = db.scalar(
            select(Inventory)
            .join(Variant)
            .where(Variant.sku == sku, Inventory.lot == "tested-attachment")
        )
        assert stock is not None
        stock.on_hand += 1
    with TestClient(app, base_url=origin) as other_buyer:
        pending_id, _, _ = pay_mixed_workshop(
            (other_buyer, sku, stores), pin=pin, host_sku=host_sku
        )
    with TestClient(app, base_url=origin, client=(uuid4().hex, 50000)) as admin:
        staff_login(admin, None)
        staff_path = f"/api/admin/bookings/{booking_id}"
        booking_view = buyer.get(f"/api/bookings/{booking_id}").json()
        checked_in = admin.post(
            f"{staff_path}/check-in",
            headers=headers,
            json={"revision": booking_view["revision"]},
        )
        assert checked_in.status_code == 200, checked_in.text
        completed = admin.post(
            f"{staff_path}/complete",
            headers=headers,
            json={
                "revision": checked_in.json()["revision"],
                "fitted_unit_ids": booking_view["unit_ids"],
            },
        )
        assert completed.status_code == 200, completed.text
        withdrawn_at = datetime(2026, 12, 15, 10, 9, tzinfo=UTC)
        with Session(engine) as db, db.begin():
            evidence = db.get(HardwareFitEvidence, int(pin))
            assert evidence is not None
            evidence.withdrawn_at = withdrawn_at

        collect_path = f"/api/admin/orders/{order_id}/collect"
        collect = admin.post(collect_path, headers=headers)
        assert collect.json()["detail"]["code"] == "fit_withdrawal_unresolved"

        revision = ScriptDirectory.from_config(Config("alembic.ini")).get_revision(
            "0018"
        )
        assert revision is not None
        with engine.connect() as connection, connection.begin() as transaction:
            with Operations.context(MigrationContext.configure(connection)):
                revision.module.downgrade()
                revision.module.upgrade()
            with Session(connection) as db:
                notice = db.get(FitNotice, booking_id)
                assert notice is not None
                assert notice.withdrawn_at == withdrawn_at
                assert notice.withdrawn_by is None and notice.resolution is None
                pending = db.get(Order, pending_id)
                assert (
                    pending is not None
                    and pending.abandoned
                    and pending.state == "checking"
                )
                assert set(
                    db.scalars(select(Hold.state).where(Hold.order_id == pending_id))
                ) == {"released"}
            transaction.rollback()

        withdraw_path = f"/api/admin/fit-rules/{pin}/withdraw"
        for _ in range(2):
            replay = admin.post(
                withdraw_path,
                headers=headers,
                json={"reason": "Reconcile old withdrawal"},
            )
            assert replay.status_code == 200, replay.text
            assert datetime.fromisoformat(replay.json()["withdrawn_at"]) == withdrawn_at
        notice_view = buyer.get(f"/api/bookings/{booking_id}").json()["fit_notice"]
        assert datetime.fromisoformat(notice_view["withdrawn_at"]) == withdrawn_at
        assert notice_view["resolution"] is None
        collect = admin.post(collect_path, headers=headers)
        assert collect.json()["detail"]["code"] == "fit_withdrawal_unresolved"
    mail = FakeMailtrap()
    while deliver_mail(engine, mail):
        pass
    for told, words in (
        (order_id, "Cửa hàng cần kiểm tra"),
        (pending_id, "chưa được xác nhận"),
    ):
        [message] = [
            item
            for item in mail.messages
            if item.purpose == "notify_fit_withdrawal"
            and item.link == f"{origin}/orders/{told}"
        ]
        assert legacy_reason in message.body and words in message.body
    with Session(engine) as db:
        pending = db.get(Order, pending_id)
        assert pending is not None and pending.abandoned and pending.state == "checking"
        assert set(
            db.scalars(select(Hold.state).where(Hold.order_id == pending_id))
        ) == {"released"}
        assert (
            db.scalar(
                select(func.count())
                .select_from(OutboxJob)
                .where(
                    OutboxJob.order_id.in_((order_id, pending_id)),
                    OutboxJob.kind == "notify_fit_withdrawal",
                )
            )
            == 2
        )


def test_fit_withdrawal_rescans_concurrent_new_pay(
    checkout_data: tuple[TestClient, str, list[int]],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    buyer, sku, stores = checkout_data
    pin, host_sku = measured_fit(sku, stores[0])
    cart, quote, _ = quote_mixed_workshop(checkout_data, pin=pin, host_sku=host_sku)
    assert quote.status_code == 201, quote.text
    scanned, resume = Event(), Event()
    scans: list[list[UUID]] = []

    def pause_first_scan(db: Session, evidence_id: int) -> list[UUID]:
        orders = affected_orders(db, evidence_id)
        scans.append(orders)
        if len(scans) == 1:
            scanned.set()
            assert resume.wait(timeout=10)
        return orders

    monkeypatch.setattr("tori.fit_withdrawal.affected_orders", pause_first_scan)
    with (
        TestClient(app, base_url=origin, client=(uuid4().hex, 50000)) as admin,
        ThreadPoolExecutor(max_workers=1) as pool,
    ):
        staff_login(admin, None)
        withdrawal = pool.submit(
            admin.post,
            f"/api/admin/fit-rules/{pin}/withdraw",
            headers=headers,
            json={"reason": "Reinspection failed"},
        )
        assert scanned.wait(timeout=10)
        try:
            paid = buyer.post(
                "/api/orders",
                headers={**headers, "Idempotency-Key": sku},
                json={
                    "checkout_id": cart["checkout_id"],
                    "revision": cart["revision"],
                    "quote_id": quote.json()["quote_id"],
                    "email": "service@example.test",
                    "name": "Buyer",
                    "phone": "000123",
                },
            )
            assert paid.status_code == 201, paid.text
            order_id = UUID(paid.json()["order_id"])
        finally:
            resume.set()
        withdrawn = withdrawal.result(timeout=10)
        assert withdrawn.status_code == 200, withdrawn.text
    assert scans == [[], [order_id], [order_id], [order_id]]
    with Session(database_engine()) as db, db.begin():
        order = db.get(Order, order_id)
        assert order is not None and order.abandoned and order.state == "checking"
        assert set(db.scalars(select(Hold.state).where(Hold.order_id == order_id))) == {
            "released"
        }
        assert (
            decide_capture(db, order_id, uuid4().hex, order.total_minor, "VND")
            == "reversal"
        )


def test_booking_move_cancel_and_dependent_pickup(
    checkout_data: tuple[TestClient, str, list[int]],
) -> None:
    client, _, stores = checkout_data
    order_id, start, amount = pay_mixed_workshop(checkout_data)
    with Session(database_engine()) as db, db.begin():
        assert decide_capture(db, order_id, uuid4().hex, amount, "VND") == "sale"
        booking = db.scalar(select(Booking).where(Booking.order_id == order_id))
        assert booking is not None
        booking_id = booking.id
    path = f"/api/bookings/{booking_id}"
    booking_data = client.get(path).json()
    with TestClient(app, base_url=origin, client=(uuid4().hex, 50000)) as staff:
        staff_login(staff, stores[0])
        day = start.astimezone(local_time).date()
        calendar = staff.get(f"/api/admin/workshop-calendar/{stores[0]}/{day}")
        assert calendar.status_code == 200, calendar.text
        assert any(
            row["id"] == str(booking_id) and row["order_id"] == str(order_id)
            for row in calendar.json()["bookings"]
        )
    cancel_path = f"/api/orders/{order_id}/cancel"

    def cancel_goods(key: str) -> Any:
        order = client.get(f"/api/orders/{order_id}").json()
        return client.post(
            cancel_path,
            headers={**headers, "Idempotency-Key": key},
            json={"revision": order["revision"]},
        )

    assert (
        cancel_goods("before-booking").json()["detail"]["code"]
        == "goods_needed_by_booking"
    )
    with TestClient(app, base_url=origin) as another:
        start_guest(another)
        assert another.get(path).status_code == 404
    moved = client.post(
        f"{path}/reschedule",
        headers=headers,
        json={
            "revision": booking_data["revision"],
            "starts_at": (start + timedelta(minutes=30)).isoformat(),
        },
    )
    assert moved.status_code == 200, moved.text
    assert (
        client.post(
            f"{path}/cancel",
            headers=headers,
            json={"revision": booking_data["revision"]},
        ).status_code
        == 409
    )
    cancelled = client.post(
        f"{path}/cancel", headers=headers, json={"revision": moved.json()["revision"]}
    )
    assert cancelled.status_code == 200, cancelled.text
    assert cancelled.json()["state"] == "cancelled_by_customer"
    assert cancelled.json()["refund_minor"] == 190000
    assert not client.get(f"/api/orders/{order_id}").json()["cancelled"]
    assert cancel_goods("after-booking").status_code == 200
    assert client.get(f"/api/orders/{order_id}").json()["cancelled"]


def test_no_show_correction_reserves_only_delta_during_refund_send(
    checkout_data: tuple[TestClient, str, list[int]],
) -> None:
    client, _, stores = checkout_data
    order_id, _, amount = pay_mixed_workshop(checkout_data)
    intent = uuid4().hex
    engine = database_engine()
    with Session(engine) as db, db.begin():
        assert decide_capture(db, order_id, intent, amount, "VND") == "sale"
        booking = db.scalar(select(Booking).where(Booking.order_id == order_id))
        assert booking is not None
        booking_id = booking.id
        booking.starts_at = database_time(db) - timedelta(minutes=14)
        booking.ends_at = booking.starts_at + timedelta(minutes=30)
        booking.net_minor = booking.gross_minor = 5
        revision = booking.revision
    path = f"/api/admin/bookings/{booking_id}"
    payload = {"revision": revision, "reason": "Customer absent"}
    sent, release = Event(), Event()

    class PendingRefund:
        def check_charge(self, intent_id: str) -> ChargeSnapshot:
            return ChargeSnapshot(intent_id, "VND", amount, False, ())

        def submit(self, intent_id: str, amount_minor: int, key: str) -> ProviderRefund:
            assert amount_minor == 3
            sent.set()
            assert release.wait(10)
            return ProviderRefund(uuid4().hex, key, amount_minor, "pending")

        def refund_event_intent(self, kind: str, object_id: str) -> str:
            raise AssertionError("No event requested")

    with (
        TestClient(app, base_url=origin, client=(uuid4().hex, 50000)) as staff,
        TestClient(app, base_url=origin, client=(uuid4().hex, 50000)) as admin,
        TestClient(app, base_url=origin, client=(uuid4().hex, 50000)) as other,
    ):
        staff_login(staff, stores[0])
        staff_login(other, stores[1])
        staff_login(admin, None)
        assert (
            other.post(f"{path}/no-show", headers=headers, json=payload).status_code
            == 404
        )
        assert (
            staff.post(f"{path}/no-show", headers=headers, json=payload).status_code
            == 409
        )
        with Session(engine) as db, db.begin():
            booking = db.get(Booking, booking_id)
            assert booking is not None
            booking.starts_at -= timedelta(minutes=1)
        assert (
            staff.post(
                f"{path}/no-show", headers=headers, json={**payload, "reason": " "}
            ).status_code
            == 422
        )
        marked = staff.post(f"{path}/no-show", headers=headers, json=payload)
        assert marked.status_code == 200, marked.text
        assert marked.json()["refund_minor"] == 3
        with Session(engine) as db:
            refund_id = db.scalar(
                select(Refund.id).where(Refund.booking_id == booking_id)
            )
            assert refund_id is not None
        correction = {"revision": marked.json()["revision"], "reason": "Shop error"}
        assert (
            staff.post(f"{path}/correct", headers=headers, json=correction).status_code
            == 403
        )
        with ThreadPoolExecutor(max_workers=1) as pool:
            in_flight = pool.submit(submit_refund, engine, PendingRefund(), refund_id)
            try:
                assert sent.wait(5)
                result = admin.post(f"{path}/correct", headers=headers, json=correction)
                assert result.status_code == 200, result.text
                assert result.json()["refund_minor"] == 2
            finally:
                release.set()
            in_flight.result(timeout=10)
        assert (
            staff.post(
                f"{path}/no-show",
                headers=headers,
                json={**payload, "revision": result.json()["revision"]},
            ).status_code
            == 409
        )
    with Session(engine) as db:
        amounts = sorted(
            db.scalars(
                select(Refund.amount_minor).where(Refund.booking_id == booking_id)
            )
        )
        assert amounts == [2, 3]
    assert client.get(f"/api/bookings/{booking_id}").json()["state"] == "corrected"


@pytest.mark.parametrize("reverse", [False, True])
def test_last_unsent_store_refunds_freight_with_booking_still_live(
    checkout_data: tuple[TestClient, str, list[int]], reverse: bool
) -> None:
    client, sku, stores = checkout_data
    order_id = create_paid_split_delivery(client, sku, stores, workshop=True)
    path = f"/api/orders/{order_id}"
    order = client.get(path).json()
    shipments = sorted(
        order["shipments"], key=lambda shipment: shipment["store_id"], reverse=reverse
    )
    revision = order["revision"]
    for ordinal, shipment in enumerate(shipments):
        result = client.post(
            f"{path}/cancel",
            headers={**headers, "Idempotency-Key": uuid4().hex},
            json={
                "revision": revision,
                "shipment_ids": [shipment["id"]],
            },
        )
        assert result.status_code == 200, result.text
        assert result.json()["refund_minor"] == (
            6_500_125 if ordinal == 0 else 6_650_125
        )
        revision = result.json()["revision"]
    with Session(database_engine()) as db:
        assert (
            db.scalar(select(Booking.state).where(Booking.order_id == order_id))
            == "booked"
        )
        assert (
            db.scalar(
                select(func.count())
                .select_from(Refund)
                .where(Refund.order_id == order_id, Refund.includes_delivery_fee)
            )
            == 1
        )


@pytest.mark.parametrize(
    "checkout_data, expected",
    [("accessory", 201), ("bike", 409)],
    indirect=["checkout_data"],
)
def test_local_pickup_lead_by_goods(
    checkout_data: tuple[TestClient, str, list[int]], expected: int
) -> None:
    client, sku, stores = checkout_data
    with Session(database_engine()) as db, db.begin():
        start = database_time(db) + timedelta(hours=2)
        slot = PickupSlot(
            store_id=stores[0],
            starts_at=start,
            ends_at=start + timedelta(hours=1),
            capacity=1,
        )
        db.add(slot)
        db.flush()
        slot_id = slot.id
    cart = client.get("/api/cart").json()
    cart = client.put(
        f"/api/cart/lines/{sku}",
        headers=headers,
        json={
            "checkout_id": cart["checkout_id"],
            "revision": cart["revision"],
            "quantity": 1,
        },
    ).json()
    quote = client.post(
        "/api/quotes",
        headers=headers,
        json={
            "checkout_id": cart["checkout_id"],
            "revision": cart["revision"],
            "locale": "vi",
            "pickup_store_id": stores[0],
            "pickup_slot_id": slot_id,
        },
    )
    assert quote.status_code == expected, quote.text
    if expected == 201:
        paid = client.post(
            "/api/orders",
            headers={**headers, "Idempotency-Key": "near-slot"},
            json={
                "checkout_id": cart["checkout_id"],
                "revision": cart["revision"],
                "quote_id": quote.json()["quote_id"],
                "email": "pickup@example.test",
                "name": "Buyer",
                "phone": "000123",
            },
        )
        assert paid.status_code == 201, paid.text
        order_id = UUID(paid.json()["order_id"])
        make_overdue(order_id)
        with Session(database_engine()) as db, db.begin():
            assert (
                decide_capture(
                    db, order_id, uuid4().hex, quote.json()["total_minor"], "VND"
                )
                == "sale"
            )


@pytest.mark.parametrize("deposit", [False, True])
def test_product_pickup_estimate_matches_checkout(
    checkout_data: tuple[TestClient, str, list[int]],
    deposit: bool,
) -> None:
    client, sku, stores = checkout_data
    with Session(database_engine()) as db, db.begin():
        variant = db.scalar(select(Variant).where(Variant.sku == sku))
        assert variant is not None
        if deposit:
            variant.price_vnd = 100_000_000
        db.execute(
            delete(Inventory).where(
                Inventory.variant_id == variant.id, Inventory.store_id == stores[1]
            )
        )
        start = database_time(db) + timedelta(days=8)
        slot = PickupSlot(
            store_id=stores[0],
            starts_at=start,
            ends_at=start + timedelta(hours=1),
            capacity=1,
        )
        db.add(slot)
        db.flush()
        late_id = slot.id
    old_slots = client.get("/api/pickup-slots", params={"store_id": stores[0]}).json()
    assert any(row["id"] == late_id and row["available"] == 1 for row in old_slots)
    estimate = client.get(f"/api/pickup-estimate/{sku}", params={"locale": "vi"})
    assert "set-cookie" not in estimate.headers
    cart = client.get("/api/cart").json()
    assert not cart["lines"]
    cart = client.put(
        f"/api/cart/lines/{sku}",
        headers=headers,
        json={
            "checkout_id": cart["checkout_id"],
            "revision": cart["revision"],
            "quantity": 1,
        },
    ).json()
    rows = []
    for store in stores:
        preview = client.post(
            "/api/quotes/preview",
            headers=headers,
            json={
                "checkout_id": cart["checkout_id"],
                "revision": cart["revision"],
                "locale": "vi",
                "pickup_store_id": store,
            },
        )
        if store == stores[1] and deposit:
            assert preview.status_code == 409, preview.text
            rows.append(
                {
                    "store_id": store,
                    "available": 0,
                    "starts_at": None,
                    "transfer_days": None,
                }
            )
            continue
        assert preview.status_code == 200, preview.text
        offer = preview.json()
        first = next(
            (
                row["starts_at"]
                for row in old_slots
                if row["id"] == offer["first_pickup_slot_id"]
            ),
            None,
        )
        if store == stores[0]:
            assert (
                offer["first_pickup_slot_id"] != late_id
                if deposit
                else first is not None
            )
        else:
            assert (
                offer["transfer_days"] == [3, 5]
                and offer["first_pickup_slot_id"] is None
            )
        rows.append(
            {
                "store_id": store,
                "available": int(store == stores[0]),
                "starts_at": first,
                "transfer_days": offer["transfer_days"],
            }
        )
    assert estimate.status_code == 200, estimate.text
    assert estimate.json() == rows


@pytest.mark.parametrize(
    "checkout_data, recorded_fitted, issue, expected",
    [
        ("accessory", False, "change_of_mind", 201),
        ("accessory", True, "change_of_mind", 409),
        ("accessory", True, "faulty", 201),
        ("accessory", True, "wrong", 201),
        ("accessory", True, "wrong_fit", 201),
        ("bike", True, "change_of_mind", 201),
        ("part", True, "change_of_mind", 201),
    ],
    indirect=["checkout_data"],
)
def test_return_uses_recorded_fitting(
    checkout_data: tuple[TestClient, str, list[int]],
    recorded_fitted: bool,
    issue: str,
    expected: int,
) -> None:
    client, sku, stores = checkout_data
    with Session(database_engine()) as db:
        kind = db.scalar(select(Product.kind).where(Product.slug == sku))
    pin, host_sku = measured_fit(sku, stores[0]) if recorded_fitted else (None, None)
    order_id, _, amount = pay_mixed_workshop(
        checkout_data,
        accessory=kind == "accessory",
        pin=pin,
        host_sku=host_sku,
    )
    with Session(database_engine()) as db, db.begin():
        assert decide_capture(db, order_id, uuid4().hex, amount, "VND") == "sale"
        booking = db.scalar(select(Booking).where(Booking.order_id == order_id))
        assert booking is not None
        booking_id = booking.id
    path = f"/api/orders/{order_id}"
    staff_path = f"/api/admin/bookings/{booking_id}"
    with Session(database_engine()) as db:
        unit_id = str(
            db.scalar(
                select(OrderUnit.id)
                .join(OrderLine)
                .where(
                    OrderLine.order_id == order_id,
                    OrderLine.sku == sku,
                )
            )
        )
    with TestClient(app, base_url=origin, client=(uuid4().hex, 50000)) as admin:
        staff_login(admin, None)
        booking_data = client.get(f"/api/bookings/{booking_id}").json()
        checked_in = admin.post(
            f"{staff_path}/check-in",
            headers=headers,
            json={
                "revision": booking_data["revision"],
            },
        )
        assert checked_in.status_code == 200, checked_in.text
        if not recorded_fitted:
            unsupported = admin.post(
                f"{staff_path}/complete",
                headers=headers,
                json={
                    "revision": checked_in.json()["revision"],
                    "fitted_unit_ids": [unit_id],
                },
            )
            assert unsupported.status_code == 409
            assert unsupported.json()["detail"]["code"] == "workshop_fit_unavailable"
        completed = admin.post(
            f"{staff_path}/complete",
            headers=headers,
            json={
                "revision": checked_in.json()["revision"],
                "fitted_unit_ids": [unit_id] if recorded_fitted else [],
            },
        )
        assert completed.status_code == 200, completed.text
        assert (
            admin.post(
                f"/api/admin/orders/{order_id}/collect", headers=headers
            ).status_code
            == 200
        )

    claim = client.post(
        f"{path}/returns",
        headers={**headers, "Idempotency-Key": issue},
        json={"unit_ids": [unit_id], "reason": "Customer report", "issue": issue},
    )
    assert claim.status_code == expected, claim.text
    if expected == 409:
        assert claim.json()["detail"]["code"] == "fitted_change_of_mind_unavailable"


def test_cancelling_completed_fit_withholds_mounted_pair_before_withdrawal(
    checkout_data: tuple[TestClient, str, list[int]],
) -> None:
    buyer, sku, stores = checkout_data
    pin, host_sku = measured_fit(sku, stores[0])
    engine = database_engine()
    with Session(engine) as db, db.begin():
        evidence = db.get(HardwareFitEvidence, int(pin))
        assert evidence is not None
        host_stock = (stores[0], evidence.host_variant_id, evidence.host_lot)
        host = db.get(Inventory, host_stock)
        assert host is not None
        host.on_hand = 1
    order_id, _, amount = pay_mixed_workshop(
        checkout_data, pin=pin, host_sku=host_sku, quantity=2
    )
    path = f"/api/orders/{order_id}"
    with Session(engine) as db, db.begin():
        assert decide_capture(db, order_id, uuid4().hex, amount, "VND") == "sale"
        booking = db.scalar(select(Booking).where(Booking.order_id == order_id))
        assert booking is not None
        booking_id = booking.id
    booking_path = f"/api/admin/bookings/{booking_id}"
    booking_data = buyer.get(f"/api/bookings/{booking_id}").json()
    pair = set(booking_data["unit_ids"])
    with (
        TestClient(app, base_url=origin, client=(uuid4().hex, 50000)) as admin,
        TestClient(app, base_url=origin, client=(uuid4().hex, 50000)) as loose,
    ):
        staff_login(admin, None)
        checked_in = admin.post(
            f"{booking_path}/check-in",
            headers=headers,
            json={"revision": booking_data["revision"]},
        )
        assert checked_in.status_code == 200, checked_in.text
        completed = admin.post(
            f"{booking_path}/complete",
            headers=headers,
            json={
                "revision": checked_in.json()["revision"],
                "fitted_unit_ids": sorted(pair),
            },
        )
        assert completed.status_code == 200, completed.text
        cancel_headers = {**headers, "Idempotency-Key": "cancel-mounted"}
        cancel_body = {"revision": buyer.get(path).json()["revision"]}
        cancelled = buyer.post(
            f"{path}/cancel", headers=cancel_headers, json=cancel_body
        )
        assert cancelled.status_code == 200, cancelled.text
        assert cancelled.json()["refund_minor"] == amount - booking_data["net_minor"]
        assert (
            buyer.post(
                f"{path}/cancel", headers=cancel_headers, json=cancel_body
            ).json()
            == cancelled.json()
        )

        cart = loose.get("/api/cart").json()
        for withdraw in (False, True):
            if withdraw:
                withdrawn = admin.post(
                    f"/api/admin/fit-rules/{pin}/withdraw",
                    headers=headers,
                    json={"reason": "Unsafe fit"},
                )
                assert withdrawn.status_code == 200, withdrawn.text
            attempted = loose.put(
                f"/api/cart/lines/{host_sku}",
                headers=headers,
                json={
                    "checkout_id": cart["checkout_id"],
                    "revision": cart["revision"],
                    "quantity": 1,
                },
            )
            assert attempted.status_code == 409, attempted.text
            assert attempted.json()["detail"]["code"] == "stock_unavailable"
            with Session(engine) as db:
                host = db.get(Inventory, host_stock)
                assert host is not None and host.on_hand == 0

    detail = buyer.get(path).json()
    assert {row["id"]: row["disposition"] for row in detail["units"]} == {
        row["id"]: "quarantined" if row["id"] in pair else "restored"
        for row in detail["units"]
    }
    assert [row["amount_minor"] for row in detail["refunds"]] == [
        cancelled.json()["refund_minor"]
    ]


@pytest.mark.parametrize("checkout_data", ["accessory"], indirect=True)
@pytest.mark.parametrize(
    "outcome",
    ["cancel", "clear_and_cancel", "collect_intake", "collect_unused", "collect_fault"],
)
def test_halted_fitted_accessory_aftercare(
    checkout_data: tuple[TestClient, str, list[int]], outcome: str
) -> None:
    buyer, sku, stores = checkout_data
    pin, host_sku = measured_fit(sku, stores[0])
    engine = database_engine()
    with Session(engine) as db, db.begin():
        evidence = db.get(HardwareFitEvidence, int(pin))
        assert evidence is not None
        host_stock = (stores[0], evidence.host_variant_id, evidence.host_lot)
        accessory_stock = (
            stores[0],
            evidence.attachment_variant_id,
            evidence.attachment_lot,
        )
        stock = db.get(Inventory, accessory_stock)
        assert stock is not None
        stock.on_hand = 3
        replacement = db.get(
            Inventory, (stores[0], evidence.attachment_variant_id, "replacement")
        )
        assert replacement is not None
        replacement.on_hand = 0
    order_id, _, amount = pay_mixed_workshop(
        checkout_data, accessory=True, pin=pin, host_sku=host_sku, quantity=2
    )
    path = f"/api/orders/{order_id}"
    admin_path = f"/api/admin/orders/{order_id}"
    with Session(engine) as db, db.begin():
        assert decide_capture(db, order_id, uuid4().hex, amount, "VND") == "sale"
        booking = db.scalar(select(Booking).where(Booking.order_id == order_id))
        assert booking is not None
        assert "fitted_return_terms" in booking.policy
        booking_id = booking.id
    booking_path = f"/api/admin/bookings/{booking_id}"
    remedy_path = f"{booking_path}/record-fit-remedy"
    booking_data = buyer.get(f"/api/bookings/{booking_id}").json()
    detail = buyer.get(path).json()
    units = detail["units"]
    accessory_line = next(line["id"] for line in detail["lines"] if line["sku"] == sku)
    pair = set(booking_data["unit_ids"])
    fitted_id = next(
        unit["id"]
        for unit in units
        if unit["line_id"] == accessory_line and unit["id"] in pair
    )
    loose_id = next(unit["id"] for unit in units if unit["id"] not in pair)
    with (
        TestClient(app, base_url=origin, client=(uuid4().hex, 50000)) as admin,
        TestClient(app, base_url=origin, client=(uuid4().hex, 50000)) as loose,
    ):
        staff_login(admin, None)
        checked_in = admin.post(
            f"{booking_path}/check-in",
            headers=headers,
            json={"revision": booking_data["revision"]},
        )
        assert checked_in.status_code == 200, checked_in.text
        withdrawn = admin.post(
            f"/api/admin/fit-rules/{pin}/withdraw",
            headers=headers,
            json={"reason": "Unsafe fit"},
        )
        assert withdrawn.status_code == 200, withdrawn.text
        booking_data = buyer.get(f"/api/bookings/{booking_id}").json()
        halted = admin.post(
            remedy_path,
            headers=headers,
            json={
                "revision": booking_data["revision"],
                "reason": "Halted with accessory mounted",
                "fitted_unit_ids": [fitted_id],
            },
        )
        assert halted.status_code == 200, halted.text
        assert halted.json()["completed_at"] is None
        assert halted.json()["fitted_unit_ids"] == [fitted_id]
        if outcome != "cancel":
            cleared = admin.post(
                remedy_path,
                headers=headers,
                json={
                    "revision": halted.json()["revision"],
                    "reason": "Safe for handover while assembled",
                    "confirmed_safe_clearance": True,
                },
            )
            assert cleared.status_code == 200, cleared.text
        if outcome.endswith("cancel"):
            cancel_headers = {**headers, "Idempotency-Key": "cancel-mounted"}
            cancel_body = {"revision": buyer.get(path).json()["revision"]}
            cancelled = buyer.post(
                f"{path}/cancel", headers=cancel_headers, json=cancel_body
            )
            assert cancelled.status_code == 200, cancelled.text
            assert (
                cancelled.json()["refund_minor"] == amount - booking_data["net_minor"]
            )
            assert (
                buyer.post(
                    f"{path}/cancel", headers=cancel_headers, json=cancel_body
                ).json()
                == cancelled.json()
            )
            if outcome == "cancel":
                removed = admin.post(
                    remedy_path,
                    headers=headers,
                    json={
                        "revision": halted.json()["revision"],
                        "reason": "Goods removed from the order",
                    },
                )
                assert removed.status_code == 200, removed.text
                assert (
                    removed.json()["fit_notice"]["resolution"]["kind"]
                    == "goods_removed_from_order"
                )
            detail = buyer.get(path).json()
            assert sorted(row["amount_minor"] for row in detail["refunds"]) == sorted(
                [booking_data["net_minor"], cancelled.json()["refund_minor"]]
            )
            assert {row["id"]: row["disposition"] for row in detail["units"]} == {
                **dict.fromkeys(pair, "quarantined"),
                loose_id: "restored",
            }
            with Session(engine) as db:
                host = db.get(Inventory, host_stock)
                accessory = db.get(Inventory, accessory_stock)
                assert host is not None and host.on_hand == 1
                assert accessory is not None and accessory.on_hand == 2
            loose_order = loose.post(
                "/api/orders",
                headers={**headers, "Idempotency-Key": "loose"},
                json=pay_request(
                    loose,
                    sku,
                    1,
                    pickup_store_id=stores[0],
                    pickup_slot_id=pickup_slot(stores[0]),
                ),
            )
            assert loose_order.status_code == 201, loose_order.text
            loose_order_id = UUID(loose_order.json()["order_id"])
            with Session(engine) as db, db.begin():
                order = db.get(Order, loose_order_id)
                assert order is not None
                assert (
                    decide_capture(
                        db, loose_order_id, uuid4().hex, order.total_minor, "VND"
                    )
                    == "sale"
                )
                assert (
                    db.scalar(
                        select(OrderUnit.lot)
                        .join(OrderLine)
                        .where(OrderLine.order_id == loose_order_id)
                    )
                    == accessory_stock[2]
                )
            loose_path = f"/api/orders/{loose_order_id}"
            loose_cancel = loose.post(
                f"{loose_path}/cancel",
                headers={**headers, "Idempotency-Key": "cancel"},
                json={"revision": loose.get(loose_path).json()["revision"]},
            )
            assert loose_cancel.status_code == 200, loose_cancel.text
            assert loose.get(loose_path).json()["units"][0]["disposition"] == "restored"
            return

        collected = admin.post(f"{admin_path}/collect", headers=headers)
        assert collected.status_code == 200, collected.text
        if outcome == "collect_intake":
            rejected = buyer.post(
                f"{path}/returns",
                headers={**headers, "Idempotency-Key": "fitted-voluntary"},
                json={
                    "unit_ids": [fitted_id],
                    "reason": "Changed mind",
                    "issue": "change_of_mind",
                },
            )
            assert rejected.status_code == 409, rejected.text
            assert (
                rejected.json()["detail"]["code"] == "fitted_change_of_mind_unavailable"
            )
            return
        fitted_issue = {"issue": "wrong_fit"} if outcome == "collect_fault" else {}
        for unit_id, issue, verified in (
            (fitted_id, fitted_issue, "wrong_fit" if fitted_issue else "unused"),
            (loose_id, {"issue": "change_of_mind"}, "unused"),
        ):
            claim = buyer.post(
                f"{path}/returns",
                headers={**headers, "Idempotency-Key": unit_id},
                json={"unit_ids": [unit_id], "reason": "Customer report", **issue},
            )
            assert claim.status_code == 201, claim.text
            claim_path = f"{admin_path}/returns/{claim.json()['claim_ids'][0]}"
            for action in ("approve", "receive"):
                updated = admin.post(
                    claim_path,
                    headers={**headers, "Idempotency-Key": f"{unit_id}-{action}"},
                    json={
                        "action": action,
                        "condition": "saleable",
                        "verified_issue": verified,
                        "reason": "Inspected",
                    },
                )
                assert updated.status_code == 200, updated.text
            settled = admin.post(
                claim_path,
                headers={**headers, "Idempotency-Key": f"{unit_id}-settle"},
                json={"action": "settle", "reason": "Inspection recorded"},
            )
            if outcome == "collect_unused" and unit_id == fitted_id:
                assert settled.status_code == 409, settled.text
                assert (
                    settled.json()["detail"]["code"] == "voluntary_return_unavailable"
                )
            else:
                assert settled.status_code == 200, settled.text
                assert settled.json()["refund_minor"] > 0
                current = next(
                    row
                    for row in buyer.get(path).json()["units"]
                    if row["id"] == unit_id
                )
                assert current["disposition"] == (
                    "quarantined" if unit_id == fitted_id else "restored"
                )


def test_guest_preview_and_workshop_availability_follow_store_calendar(
    checkout_data: tuple[TestClient, str, list[int]],
) -> None:
    client, _, stores = checkout_data
    services = client.get("/api/services").json()
    assert len(services["services"]) == 5
    assert services["fitted_return_terms"]["revision"] == 1
    with Session(database_engine()) as db:
        today = database_time(db).astimezone(local_time).date()
        day = max(
            today, db.scalar(select(func.max(WorkshopDay.day))) or today
        ) + timedelta(days=3)
    admin_path = f"/api/admin/workshop/days/{stores[0]}/{day}"
    calendar = {"revision": 0, "intervals": [[480, 540]]}
    with (
        TestClient(app, base_url=origin, client=(uuid4().hex, 50000)) as admin,
        TestClient(app, base_url=origin, client=(uuid4().hex, 50000)) as staff,
    ):
        staff_login(admin, None)
        staff_login(staff, stores[1])
        assert staff.put(admin_path, headers=headers, json=calendar).status_code == 403
        created = admin.put(admin_path, headers=headers, json=calendar)
        assert created.status_code == 200, created.text
        assert admin.put(admin_path, headers=headers, json=calendar).status_code == 409

    def availability(store_id: int) -> Any:
        return client.get(
            "/api/workshop/availability",
            params={
                "store_id": store_id,
                "day": day.isoformat(),
                "service": "quick-check",
            },
        ).json()

    starts = availability(stores[0])["starts_at"]
    assert len(starts) == 3
    assert availability(stores[1])["starts_at"] == []
    cart = client.get("/api/cart").json()
    edited = client.post(
        "/api/cart/services",
        headers=headers,
        json={
            "checkout_id": cart["checkout_id"],
            "revision": cart["revision"],
            "service": "quick-check",
            "store_id": stores[0],
            "starts_at": starts[0],
        },
    )
    assert edited.status_code == 201, edited.text
    body = {
        "checkout_id": edited.json()["checkout_id"],
        "revision": edited.json()["revision"],
        "locale": "vi",
    }
    with TestClient(app, base_url=origin) as stranger:
        denied = stranger.post("/api/quotes/preview", headers=headers, json=body)
        assert denied.status_code == 404
        assert "set-cookie" not in denied.headers
    stale = client.post(
        "/api/quotes/preview",
        headers=headers,
        json={**body, "revision": cart["revision"]},
    )
    assert stale.status_code == 409
    with Session(database_engine()) as db:

        def quote_count() -> int:
            return (
                db.scalar(
                    select(func.count())
                    .select_from(Quote)
                    .where(Quote.checkout_id == UUID(cart["checkout_id"]))
                )
                or 0
            )

        assert quote_count() == 0
        preview = client.post("/api/quotes/preview", headers=headers, json=body)
        assert preview.status_code == 200, preview.text
        assert "quote_id" not in preview.json()
        assert preview.json()["discount_applies_to"] == "goods"
        assert preview.json()["total_minor"] == 190_000
        assert quote_count() == 0
    quote = client.post("/api/quotes", headers=headers, json=body)
    assert quote.status_code == 201, quote.text
    paid = client.post(
        "/api/orders",
        headers={**headers, "Idempotency-Key": "calendar-hold"},
        json={
            **body,
            "quote_id": quote.json()["quote_id"],
            "email": "pickup@example.test",
            "name": "Buyer",
            "phone": "000123",
        },
    )
    assert paid.status_code == 201, paid.text
    assert availability(stores[0])["starts_at"] == [starts[-1]]
    assert availability(stores[1])["starts_at"] == []


def test_verified_reviews(checkout_data: tuple[TestClient, str, list[int]]) -> None:
    _, sku, stores = checkout_data
    buyer = TestClient(app, base_url=origin, client=(sku, 5000))
    path = f"/api/products/{sku}/reviews"
    eligible = f"/api/me/products/{sku}/review-lines"
    assert buyer.get(path).json()["items"] == []
    email = f"{sku}@example.test"
    with Session(database_engine()) as db, db.begin():
        db.add(User(email=email, password_hash=passwords.hash("local-test")))
    login = {"email": email, "password": "local-test"}
    assert buyer.post("/api/auth/login", headers=headers, json=login).status_code == 200
    order_id = create_paid_split_delivery(buyer, sku, stores)
    with Session(database_engine()) as db:
        line_id = str(
            db.scalar(select(OrderLine.id).where(OrderLine.order_id == order_id))
        )
    review = {"rating": 4, "body": "Test <b>text</b>"}
    data = {"line_id": line_id, **review}
    assert buyer.get(eligible).json() == []
    assert buyer.post(path, headers=headers, json=data).status_code == 404
    detail = buyer.get(f"/api/orders/{order_id}").json()
    shipment = detail["shipments"][0]["id"]
    unit = next(row["id"] for row in detail["units"] if row["shipment_id"] == shipment)
    action = f"/api/admin/orders/{order_id}/shipments/{shipment}"
    with TestClient(app, base_url=origin, client=(uuid4().hex, 5000)) as admin:
        staff_login(admin, None)
        assert (
            admin.post(
                f"{action}/dispatch", headers=headers, json={"tracking": "TEST"}
            ).status_code
            == 200
        )
        assert buyer.post(path, headers=headers, json=data).status_code == 404
        # A concurrent delivery may be visible before submission or only after it.
        with ThreadPoolExecutor(max_workers=2) as pool:
            delivery = pool.submit(admin.post, f"{action}/deliver", headers=headers)
            check = pool.submit(buyer.get, eligible)
            assert delivery.result().status_code == 200
            assert check.result().json() in ([], [{"line_id": line_id, "sku": sku}])
        # The only delivered unit is returned before the buyer writes a review.
        claim = buyer.post(
            f"/api/orders/{order_id}/returns",
            headers={**headers, "Idempotency-Key": "return"},
            json={"unit_ids": [unit], "reason": "Size"},
        )
        assert claim.status_code == 201, claim.text
        claim_id = claim.json()["claim_ids"][0]
        for step in ("approve", "receive", "settle"):
            result = admin.post(
                f"/api/admin/orders/{order_id}/returns/{claim_id}",
                headers={**headers, "Idempotency-Key": step},
                json={
                    "action": step,
                    "condition": "saleable",
                    "verified_issue": "unused",
                    "reason": "Unused and intact",
                },
            )
            assert result.status_code == 200, result.text
    assert buyer.get(eligible).json() == [{"line_id": line_id, "sku": sku}]
    assert buyer.get(eligible).headers["cache-control"] == "no-store"
    other = uuid4().hex
    with Session(database_engine()) as db, db.begin():
        db.add(
            Product(slug=other, category="city", kind="accessory", lifecycle="active")
        )
        db.add(
            User(
                email=f"{other}@example.test",
                password_hash=passwords.hash("local-test"),
            )
        )
    assert (
        buyer.post(path.replace(sku, other), headers=headers, json=data).status_code
        == 404
    )
    assert buyer.post(path, json=data).status_code == 403
    for invalid in ({"rating": 0}, {"rating": 6}, {"body": "  "}, {"author_id": other}):
        assert (
            buyer.post(path, headers=headers, json={**data, **invalid}).status_code
            == 422
        )
    with TestClient(app, base_url=origin, client=(other, 5000)) as stranger:
        assert stranger.post(path, headers=headers, json=data).status_code == 401
        assert (
            stranger.post(
                "/api/auth/login",
                headers=headers,
                json={**login, "email": f"{other}@example.test"},
            ).status_code
            == 200
        )
        assert stranger.get(eligible).json() == []
        assert stranger.post(path, headers=headers, json=data).status_code == 404

    both = Barrier(2)

    def submit() -> int:
        with TestClient(app, base_url=origin, client=(uuid4().hex, 5000)) as tab:
            tab.cookies.update(buyer.cookies)
            both.wait(timeout=10)
            return int(tab.post(path, headers=headers, json=data).status_code)

    with ThreadPoolExecutor(max_workers=2) as pool:
        attempts = [pool.submit(submit) for _ in range(2)]
        assert sorted(f.result() for f in attempts) == [201, 409]
    shown = buyer.get(path).json()
    assert [(row["rating"], row["body"]) for row in shown["items"]] == [
        (4, data["body"])
    ]
    assert shown["real"] == {"count": 1, "average": 4.0}
    assert buyer.get(eligible).json() == []
    buyer.close()


def test_verified_reviews_claim_and_collection(
    checkout_data: tuple[TestClient, str, list[int]], full_cap: None
) -> None:
    guest, sku, stores = checkout_data
    body = pay_request(
        guest,
        sku,
        1,
        discount_codes=[add_code(sku)],
        pickup_store_id=stores[0],
        pickup_slot_id=pickup_slot(stores[0]),
    )
    email = f"{sku}@example.test"
    order_id = UUID(
        guest.post(
            "/api/orders",
            headers={**headers, "Idempotency-Key": "free"},
            json={**body, "email": email},
        ).json()["order_id"]
    )
    with Session(database_engine()) as db, db.begin():
        user = User(email=email, password_hash=passwords.hash("local-test"))
        db.add(user)
        line_id = str(
            db.scalar(select(OrderLine.id).where(OrderLine.order_id == order_id))
        )
        author = user.id
    path = f"/api/products/{sku}/reviews"
    eligible = f"/api/me/products/{sku}/review-lines"
    collect = f"/api/admin/orders/{order_id}/collect"
    data = {"line_id": line_id, "rating": 5, "body": "Test"}
    with (
        TestClient(app, base_url=origin, client=(sku, 5000)) as buyer,
        TestClient(app, base_url=origin, client=(uuid4().hex, 5000)) as staff,
        TestClient(app, base_url=origin, client=(uuid4().hex, 5000)) as other,
    ):
        staff_login(staff, stores[0])
        staff_login(other, stores[1])
        assert (
            buyer.post(
                "/api/auth/login",
                headers=headers,
                json={"email": email, "password": "local-test"},
            ).status_code
            == 200
        )
        assert other.post(collect, headers=headers).status_code == 404
        assert buyer.get(eligible).json() == []
        assert staff.post(collect, headers=headers).status_code == 200
        assert guest.get(eligible).status_code == 200
        assert guest.get(eligible).json() is None
        assert guest.post(path, headers=headers, json=data).status_code == 401
        assert buyer.post(path, headers=headers, json=data).status_code == 404
        with Session(database_engine()) as db, db.begin():
            db.add(OrderClaim(order_id=order_id, user_id=author))
        assert buyer.post(path, headers=headers, json=data).status_code == 201
        for clerk in (staff, other):
            assert clerk.get(eligible).json() == []
            assert clerk.post(path, headers=headers, json=data).status_code == 401
            [row] = clerk.get(path).json()["items"]
            assert (row["rating"], row["body"]) == (5, "Test")
        desk = f"/api/admin/products/{sku}/reviews"
        with TestClient(app, base_url=origin, client=(uuid4().hex, 5000)) as admin:
            staff_login(admin, None)
            row = admin.get(desk).json()[0]
            action = f"/api/admin/reviews/{row['id']}"
            change = {"hidden": True, "reason": "Test reason"}
            for denied in (staff, other, buyer, guest):
                assert denied.get(desk).status_code == 403
                assert (
                    denied.patch(action, headers=headers, json=change).status_code
                    == 403
                )
            assert (
                admin.patch(
                    action, headers=headers, json={**change, "reason": " "}
                ).status_code
                == 422
            )
            assert admin.patch(action, headers=headers, json=change).status_code == 204
            assert guest.get(path).json()["items"] == []
            assert buyer.post(path, headers=headers, json=data).status_code == 409
            assert (
                admin.patch(
                    action, headers=headers, json={**change, "hidden": False}
                ).status_code
                == 204
            )
            [shown] = guest.get(path).json()["items"]
            assert (shown["rating"], shown["body"]) == (5, "Test")
            with Session(database_engine()) as db:
                audit = db.scalars(
                    select(ReviewChange)
                    .where(ReviewChange.review_id == UUID(row["id"]))
                    .order_by(ReviewChange.id)
                ).all()
                assert [(entry.hidden, entry.reason) for entry in audit] == [
                    (True, "Test reason"),
                    (False, "Test reason"),
                ]
                assert {
                    db.scalar(select(User.role).where(User.id == entry.actor_id))
                    for entry in audit
                } == {"admin"}


def test_handover_ownership_and_scope(
    checkout_data: tuple[TestClient, str, list[int]],
) -> None:
    _, sku, stores = checkout_data
    client = TestClient(app, base_url=origin, client=(uuid4().hex, 50000))
    order_id = create_paid_split_delivery(client, sku, stores)
    path = f"/api/orders/{order_id}/handover"
    assert client.get("/api/me/bikes").status_code == 401
    with Session(database_engine()) as db, db.begin():
        user = User(
            email=f"{sku}@example.test", password_hash=passwords.hash("local-test")
        )
        db.add(user)
        db.flush()
        uid = user.id
        units = list(
            db.scalars(
                select(OrderUnit)
                .join(OrderLine)
                .where(OrderLine.order_id == order_id)
                .order_by(OrderUnit.source_store_id)
            )
        )
        bike = str(units[0].id)
        shipment_id = units[0].shipment_id
    assert client.post(
        "/api/auth/login",
        headers=headers,
        json={"email": f"{sku}@example.test", "password": "local-test"},
    ).is_success
    assert client.get("/api/me/bikes").json() == []
    assert client.get(path).status_code == 404
    with Session(database_engine()) as db, db.begin():
        db.add(OrderClaim(order_id=order_id, user_id=uid))
    assert client.get(path).json() == []
    with Session(database_engine()) as db, db.begin():
        shipment = db.get(Shipment, shipment_id)
        assert shipment
        shipment.status = "delivered"
        shipment.delivered_at = database_time(db)
    cards = client.get("/api/me/bikes").json()
    assert len(cards) == 1 and cards[0]["bike_unit_id"] == bike
    assert cards[0]["events"] == []

    def poster() -> str | None:
        media = client.get("/api/me/bikes").json()[0]["media"]
        assert media is None or media["glb_path"] is None
        return media and str(media["poster_path"])

    # Without reviewed media: the photo it was sold with, else the one the shop has.
    assert poster() is None
    with Session(database_engine()) as db, db.begin():
        line = db.scalars(select(OrderLine).where(OrderLine.order_id == order_id)).one()
        product = db.get_one(Product, db.get_one(Variant, line.variant_id).product_id)
        product.provenance = {
            **product.provenance,
            "photos": [
                {"url": "/photos/example/1.webp", "color": "another"},
                {"url": "/photos/example/2.webp", "color": line.finish},
            ],
        }
    assert poster() == "/photos/example/2.webp"
    with Session(database_engine()) as db, db.begin():
        line = db.scalars(select(OrderLine).where(OrderLine.order_id == order_id)).one()
        line.photos = [
            {"url": "/api/catalogue/photos/sold", "alt_vi": "", "alt_en": ""}
        ]
    assert poster() == "/api/catalogue/photos/sold"
    parts_path = f"/api/me/bikes/{bike}/parts"
    add_path = f"/api/me/bikes/{bike}/items"
    assert client.get(parts_path).json() == []
    _, part = measured_fit(sku, stores[0])
    cart = client.get("/api/cart").json()
    addition = {
        "checkout_id": cart["checkout_id"],
        "revision": cart["revision"],
        "sku": part,
        "loose": True,
    }
    with TestClient(app, base_url=origin, client=(uuid4().hex, 50000)) as other:
        email = f"foreign-{sku}@example.test"
        with Session(database_engine()) as db, db.begin():
            db.add(User(email=email, password_hash=passwords.hash("local-test")))
        assert other.post(
            "/api/auth/login",
            headers=headers,
            json={"email": email, "password": "local-test"},
        ).is_success
        assert other.get("/api/me/bikes").json() == []
        assert other.get(path).status_code == 404
        assert other.get(parts_path).status_code == 404
        other_cart = other.get("/api/cart").json()
        assert (
            other.post(
                add_path,
                json={
                    **addition,
                    "checkout_id": other_cart["checkout_id"],
                    "revision": other_cart["revision"],
                },
                headers=headers,
            ).status_code
            == 404
        )
    assert (
        client.post(
            add_path,
            json={**addition, "checkout_id": str(uuid4())},
            headers=headers,
        ).status_code
        == 409
    )
    assert (
        client.post(
            add_path, json={**addition, "sku": sku}, headers=headers
        ).status_code
        == 409
    )
    added = client.post(add_path, json=addition, headers=headers)
    assert added.status_code == 201, added.text
    cart = added.json()
    assert [(x["sku"], x["bike_unit_id"]) for x in cart["lines"]] == [(part, bike)]
    proposal = client.post(
        "/api/chat",
        json={"intent": "propose", "sku": part, "quantity": 1},
        headers=headers,
    )
    assert proposal.status_code == 409
    assert proposal.json()["detail"]["code"] == "bike_item_quantity_fixed"
    quote = {
        "revision": cart["revision"],
        "checkout_id": cart["checkout_id"],
        "locale": "vi",
        "pickup_store_id": stores[0],
        "pickup_slot_id": pickup_slot(stores[0]),
    }
    priced = client.post("/api/quotes", json=quote, headers=headers)
    assert priced.status_code == 201, priced.text
    assert priced.json()["total_minor"] == 100000
    post = f"/api/admin/orders/{order_id}/handover"
    body = {"bike_unit_id": bike, "unit_id": bike, "kind": "inspection", "previous": 0}
    assert client.post(post, json=body, headers=headers).status_code == 403
    with TestClient(app, base_url=origin, client=(uuid4().hex, 50000)) as staff:
        staff_login(staff, stores[1])
        assert staff.post(post, json=body, headers=headers).status_code == 404
        assert staff.get(path).status_code == 401
    with TestClient(app, base_url=origin, client=(uuid4().hex, 50000)) as staff:
        staff_login(staff, stores[0])
        units = staff.get(f"/api/admin/orders/{order_id}").json()["units"]
        assert {row["can_hand_over"] for row in units} == {True}
        with ThreadPoolExecutor(2) as pool:
            assert sorted(
                pool.map(
                    lambda _: staff.post(post, json=body, headers=headers).status_code,
                    range(2),
                )
            ) == [201, 409]
        with Session(database_engine()) as db:
            first_event_id = db.scalars(
                select(HandoverEvent.id).where(HandoverEvent.bike_unit_id == UUID(bike))
            ).one()
        for bad_sub in (
            {
                "bike_unit_id": bike,
                "unit_id": bike,
                "kind": "replacement",
                "previous": first_event_id,
            },
            {
                "bike_unit_id": bike,
                "unit_id": bike,
                "kind": "replacement",
                "previous": first_event_id,
                "substitute_sku": sku,
                "substitute_lot": "alt-lot",
            },
        ):
            missing_consent = staff.post(post, json=bad_sub, headers=headers)
            assert missing_consent.status_code == 409, missing_consent.text
            assert missing_consent.json()["detail"] == {"code": "consent_required"}
        with Session(database_engine()) as db:
            assert db.scalars(
                select(HandoverEvent.id).where(HandoverEvent.bike_unit_id == UUID(bike))
            ).all() == [first_event_id]
        replaced = staff.post(
            post,
            json={
                "bike_unit_id": bike,
                "unit_id": bike,
                "kind": "replacement",
                "previous": first_event_id,
                "substitute_sku": sku,
                "substitute_lot": "alt-lot",
                "consent_reference": "call-ref-123",
            },
            headers=headers,
        )
        assert replaced.status_code == 201, replaced.text
        with Session(database_engine()) as db:
            saved_event = db.get_one(HandoverEvent, replaced.json()["id"])
            assert saved_event.facts["consent_reference"] == "call-ref-123"
        for view_url in (path, "/api/me/bikes"):
            viewed = client.get(view_url)
            assert viewed.status_code == 200
            assert "consent_reference" not in viewed.text
            assert "call-ref-123" not in viewed.text
            assert viewed.json()[0]["events"][-1]["lot"] == "alt-lot"
    with Session(database_engine()) as db, db.begin():
        unit = db.get(OrderUnit, UUID(bike))
        assert unit
        unit.disposition = "restored"
    assert client.get("/api/me/bikes").json() == []
    assert client.get(path).json()[0]["events"][0]["kind"] == "inspection"
    assert client.get(parts_path).status_code == 404
    assert (
        client.post(
            add_path, json={**addition, "revision": cart["revision"]}, headers=headers
        ).status_code
        == 404
    )
    assert client.post("/api/quotes", json=quote, headers=headers).status_code == 404
    pay = {
        "revision": cart["revision"],
        "checkout_id": cart["checkout_id"],
        "quote_id": priced.json()["quote_id"],
        "name": "Buyer",
        "email": "buyer@example.test",
        "phone": "000123",
    }
    assert (
        client.post(
            "/api/orders",
            headers={**headers, "Idempotency-Key": "after-return"},
            json=pay,
        ).status_code
        == 404
    )


def test_handover_unit_already_assigned(
    checkout_data: tuple[TestClient, str, list[int]],
) -> None:
    buyer, sku, stores = checkout_data
    _, part = measured_fit(sku, stores[0])
    cart = buyer.get("/api/cart").json()
    for item_sku, qty in ((sku, 2), (part, 1)):
        edited = buyer.put(
            f"/api/cart/lines/{item_sku}",
            headers=headers,
            json={
                "checkout_id": cart["checkout_id"],
                "revision": cart["revision"],
                "quantity": qty,
            },
        )
        assert edited.status_code == 200, edited.text
        cart = edited.json()
    quoted = buyer.post(
        "/api/quotes",
        headers=headers,
        json={
            "checkout_id": cart["checkout_id"],
            "revision": cart["revision"],
            "locale": "vi",
            "pickup_store_id": stores[0],
            "pickup_slot_id": pickup_slot(stores[0]),
        },
    )
    assert quoted.status_code == 201, quoted.text
    quote = quoted.json()
    paid = buyer.post(
        "/api/orders",
        headers={**headers, "Idempotency-Key": "handover-dup"},
        json={
            "checkout_id": cart["checkout_id"],
            "revision": cart["revision"],
            "quote_id": quote["quote_id"],
            "name": "Buyer",
            "email": "buyer@example.test",
            "phone": "000123",
        },
    )
    assert paid.status_code == 201, paid.text
    order_id = UUID(paid.json()["order_id"])
    with Session(database_engine()) as db, db.begin():
        assert (
            decide_capture(
                db, order_id, f"handover-dup-{sku}", quote["total_minor"], "VND"
            )
            == "sale"
        )
        rows = list(
            db.execute(
                select(OrderUnit, OrderLine)
                .join(OrderLine)
                .where(OrderLine.order_id == order_id)
                .order_by(OrderUnit.ordinal)
            ).tuples()
        )
        bikes = [unit.id for unit, line in rows if line.size is not None]
        part_unit = next(unit.id for unit, line in rows if line.size is None)
    assert len(bikes) == 2
    post = f"/api/admin/orders/{order_id}/handover"
    with TestClient(app, base_url=origin, client=(f"dup-staff-{sku}", 50000)) as staff:
        staff_login(staff, stores[0])
        collected = staff.post(f"/api/admin/orders/{order_id}/collect", headers=headers)
        assert collected.status_code == 200, collected.text
        first = staff.post(
            post,
            headers=headers,
            json={
                "bike_unit_id": str(bikes[0]),
                "unit_id": str(part_unit),
                "kind": "loose",
                "previous": 0,
            },
        )
        assert first.status_code == 201, first.text
        dup = staff.post(
            post,
            headers=headers,
            json={
                "bike_unit_id": str(bikes[1]),
                "unit_id": str(part_unit),
                "kind": "loose",
                "previous": 0,
            },
        )
        assert dup.status_code == 409, dup.text
        assert dup.json()["detail"] == {"code": "unit_already_assigned"}
    with Session(database_engine()) as db:
        assert (
            len(
                db.scalars(
                    select(HandoverEvent.id).where(HandoverEvent.unit_id == part_unit)
                ).all()
            )
            == 1
        )
        assert (
            db.scalars(
                select(HandoverEvent.id).where(HandoverEvent.bike_unit_id == bikes[1])
            ).all()
            == []
        )


@pytest.mark.parametrize("expires_while_locked", [False, True])
def test_handover_records_later_purchased_part(
    checkout_data: tuple[TestClient, str, list[int]],
    expires_while_locked: bool,
) -> None:
    buyer, sku, stores = checkout_data
    bike_order = create_paid_split_delivery(buyer, sku, stores)
    with Session(database_engine()) as db, db.begin():
        user = User(
            email=f"later-{sku}@example.test",
            password_hash=passwords.hash("local-test"),
        )
        db.add(user)
        db.flush()
        db.add(OrderClaim(order_id=bike_order, user_id=user.id))
        for shipment in db.scalars(
            select(Shipment).where(Shipment.order_id == bike_order)
        ):
            shipment.status = "delivered"
            shipment.delivered_at = database_time(db)
    assert buyer.post(
        "/api/auth/login",
        headers=headers,
        json={"email": f"later-{sku}@example.test", "password": "local-test"},
    ).is_success
    _, part = measured_fit(sku, stores[0])
    with Session(database_engine()) as db:
        bikes = list(
            db.scalars(
                select(OrderUnit)
                .join(OrderLine)
                .where(
                    OrderLine.order_id == bike_order,
                )
                .order_by(OrderUnit.source_store_id)
            )
        )
        bike, wrong_bike = (str(unit.id) for unit in bikes)
    cart = buyer.get("/api/cart").json()
    added = buyer.post(
        f"/api/me/bikes/{bike}/items",
        headers=headers,
        json={
            "sku": part,
            "checkout_id": cart["checkout_id"],
            "revision": cart["revision"],
            "loose": True,
        },
    )
    assert added.status_code == 201, added.text
    cart = added.json()
    quote = buyer.post(
        "/api/quotes",
        headers=headers,
        json={
            "checkout_id": cart["checkout_id"],
            "revision": cart["revision"],
            "locale": "vi",
            "delivery_locality": sku,
            "delivery_address": "Example address",
        },
    )
    assert quote.status_code == 201, quote.text
    pay = {
        "checkout_id": cart["checkout_id"],
        "revision": cart["revision"],
        "quote_id": quote.json()["quote_id"],
        "name": "Buyer",
        "email": f"later-{sku}@example.test",
        "phone": "000123",
    }
    if expires_while_locked:
        engine = database_engine()
        with Session(engine) as db, db.begin():
            saved = db.get(Quote, UUID(pay["quote_id"]))
            assert saved is not None
            deadline = database_time(db) + timedelta(seconds=3)
            saved.expires_at = deadline
        with ThreadPoolExecutor(max_workers=1) as pool:
            with Session(engine) as blocker, blocker.begin():
                blocker.get(Order, bike_order, with_for_update=True)
                lock_pid = blocker.scalar(select(func.pg_backend_pid()))
                attempt = pool.submit(
                    buyer.post,
                    "/api/orders",
                    headers={**headers, "Idempotency-Key": "later-part"},
                    json=pay,
                )
                while database_time(blocker) < deadline:
                    blocker.execute(text("SELECT pg_stat_clear_snapshot()"))
                    if blocker.scalar(
                        text(
                            "SELECT EXISTS (SELECT 1 FROM pg_stat_activity WHERE :pid = ANY(pg_blocking_pids(pid)))"
                        ),
                        {"pid": lock_pid},
                    ):
                        break
                    blocker.execute(text("SELECT pg_sleep(0.01)"))
                else:
                    pytest.fail("Payment did not reach the locked bike before expiry")
                blocker.execute(
                    text(
                        "SELECT pg_sleep(greatest(0, extract(epoch FROM :deadline - clock_timestamp())) + 0.02)"
                    ),
                    {"deadline": deadline},
                )
            expired = attempt.result(timeout=5)
        assert expired.status_code == 409, expired.text
        assert expired.json()["detail"]["code"] == "quote_expired"
        with Session(engine) as db:
            assert (
                db.scalar(
                    select(Order.id).where(
                        Order.checkout_id == UUID(cart["checkout_id"])
                    )
                )
                is None
            )
            assert (
                db.scalar(
                    select(Inventory.held).join(Variant).where(Variant.sku == part)
                )
                == 0
            )
        return
    paid = buyer.post(
        "/api/orders",
        headers={**headers, "Idempotency-Key": "later-part"},
        json=pay,
    )
    assert paid.status_code == 201, paid.text
    part_order = UUID(paid.json()["order_id"])
    with Session(database_engine()) as db, db.begin():
        assert decide_capture(db, part_order, f"later-{sku}", 250000, "VND") == "sale"
        part_unit = db.scalars(
            select(OrderUnit).join(OrderLine).where(OrderLine.order_id == part_order)
        ).one()
        unit_id = str(part_unit.id)
        shipment_id = part_unit.shipment_id
    detail_path = f"/api/admin/orders/{part_order}"
    post = f"{detail_path}/handover"
    body = {
        "bike_unit_id": bike,
        "unit_id": unit_id,
        "kind": "installed",
        "position": "valve",
        "previous": 0,
    }
    assert buyer.post(post, json=body, headers=headers).status_code == 403
    with TestClient(app, base_url=origin, client=(uuid4().hex, 50000)) as staff:
        staff_login(staff, stores[1])
        assert staff.post(post, json=body, headers=headers).status_code == 404
    with TestClient(app, base_url=origin, client=(uuid4().hex, 50000)) as staff:
        staff_login(staff, stores[0])
        assert staff.post(post, json=body, headers=headers).status_code == 409
        with Session(database_engine()) as db, db.begin():
            part_shipment = db.get(Shipment, shipment_id)
            assert part_shipment
            part_shipment.status = "delivered"
            part_shipment.delivered_at = database_time(db)
        assert (
            staff.post(
                post, json={**body, "bike_unit_id": wrong_bike}, headers=headers
            ).status_code
            == 404
        )
        with Session(database_engine()) as db, db.begin():
            claim = db.get(OrderClaim, bike_order)
            assert claim
            owner = claim.user_id
            other = User(email=f"other-later-{sku}@example.test")
            db.add(other)
            db.flush()
            claim.user_id = other.id
        assert staff.get(detail_path).json()["units"][0]["owned_bike"] is None
        assert staff.post(post, json=body, headers=headers).status_code == 404
        with Session(database_engine()) as db, db.begin():
            claim = db.get(OrderClaim, bike_order)
            assert claim
            claim.user_id = owner
        assert staff.get(detail_path).json()["units"][0]["owned_bike"]["id"] == bike
        locked_order_queries: list[tuple[str, Any]] = []

        def capture_order_locks(
            _connection: Any,
            _cursor: Any,
            statement: str,
            parameters: Any,
            _context: Any,
            _executemany: bool,
        ) -> None:
            if "FROM orders" in statement and "FOR UPDATE" in statement:
                locked_order_queries.append((statement, parameters))

        engine = database_engine()
        sqlalchemy_event.listen(engine, "before_cursor_execute", capture_order_locks)
        try:
            recorded = staff.post(post, json=body, headers=headers)
        finally:
            sqlalchemy_event.remove(
                engine, "before_cursor_execute", capture_order_locks
            )
        assert recorded.status_code == 201, recorded.text
        statement, parameters = locked_order_queries[0]
        assert "ORDER BY orders.id FOR UPDATE" in statement
        assert set(parameters.values()) == {bike_order, part_order}
        assert staff.post(post, json=body, headers=headers).status_code == 409
    cards = buyer.get(f"/api/orders/{bike_order}/handover").json()
    event = next(card["events"][0] for card in cards if card["bike_unit_id"] == bike)
    assert (event["kind"], event["unit_id"], event["sku"], event["position"]) == (
        "installed",
        unit_id,
        part,
        "valve",
    )
    with database_engine().begin() as connection:
        migration = ScriptDirectory.from_config(Config("alembic.ini")).get_revision(
            "f_handover"
        )
        assert migration is not None
        with (
            Operations.context(MigrationContext.configure(connection)),
            pytest.raises(DBAPIError, match="Handover data"),
        ):
            migration.module.downgrade()


def test_handover_reviewed_parts(
    checkout_data: tuple[TestClient, str, list[int]],
) -> None:
    client, sku, stores = checkout_data
    _, part = measured_fit(sku, stores[0])
    path = f"/api/products/{sku}/parts?sku={sku}"
    with Session(database_engine()) as db, db.begin():
        host = db.scalar(select(Variant).where(Variant.sku == sku))
        assert host
        media = ProductMedia(
            product_id=host.product_id,
            finish_name="black",
            version="one",
            poster_path="/fixture.webp",
            angle_paths=[],
            rights_record="fixture",
            photo_reviewed_at=database_time(db),
        )
        db.add(media)
        db.flush()
        point = PartHotspot(
            variant_id=host.id,
            revision=host.revision,
            media_id=media.id,
            details={
                "en": "Valve",
                "vi": "Van",
                "interface": "valve",
                "services": ["quick-check"],
                "skus": [part],
            },
        )
        db.add(point)
        db.flush()
        key = point.id
    assert client.get(path).json() == []
    with Session(database_engine()) as db, db.begin():
        row = db.get(PartHotspot, key)
        assert row
        row.reviewed_at = database_time(db)
    info = client.get(path).json()[0]
    assert info["position"] is None and info["dimension"] is None
    assert info["options"][0]["result"] == "unknown"
    assert [p["total_minor"] for p in info["options"][0]["previews"]] == [
        100000,
        100000,
    ]
    assert info["services"][0]["code"] == "quick-check"
    with Session(database_engine()) as db, db.begin():
        host = db.scalar(select(Variant).where(Variant.sku == sku))
        item = db.scalar(select(Variant).where(Variant.sku == part))
        point = db.get_one(PartHotspot, key)
        assert host and item and point
        point.details = {**point.details, "dimension": "Presta"}
        for stock in db.scalars(
            select(Inventory).where(Inventory.variant_id == host.id)
        ):
            stock.on_hand = 0
        db.add(
            Inventory(
                store_id=stores[0], variant_id=host.id, lot="bike-fixture", on_hand=1
            )
        )
        source = {
            "kind": "measurement",
            "reference": "Valve fixture",
            "recorded_on": "2026-12-15",
        }
        evidence = HardwareFitEvidence(
            host_variant_id=host.id,
            host_revision=host.revision,
            attachment_variant_id=item.id,
            attachment_revision=item.revision,
            host_lot="bike-fixture",
            attachment_lot="tested-host",
            interface="valve",
            evidence={
                "dimensions": {
                    "kind": "standard",
                    "host_standard": "presta",
                    "attachment_standard": "presta",
                },
                "host_source": source,
                "attachment_source": source,
                "installation_source": source,
            },
        )
        db.add(evidence)
        db.flush()
        evidence_id = evidence.id
    assert client.get(path).json()[0]["options"][0]["result"] == "fits"
    with Session(database_engine()) as db, db.begin():
        evidence = db.get_one(HardwareFitEvidence, evidence_id)
        evidence.withdrawn_at = database_time(db)
    assert client.get(path).json()[0]["options"][0]["result"] == "unknown"
    with Session(database_engine()) as db, db.begin():
        host = db.scalar(select(Variant).where(Variant.sku == sku))
        assert host
        host.revision += 1
    assert client.get(path).json() == []


def test_a_collected_order_cannot_be_cancelled_for_a_refund(
    checkout_data: tuple[TestClient, str, list[int]],
) -> None:
    client, sku, (store, _) = checkout_data
    where = {"pickup_store_id": store, "pickup_slot_id": pickup_slot(store)}
    key = {**headers, "Idempotency-Key": "taken"}
    body = pay_request(client, sku, 1, **where)
    order_id = client.post("/api/orders", headers=key, json=body).json()["order_id"]
    path = f"/api/orders/{order_id}"
    with Session(database_engine()) as db, db.begin():
        decide_capture(db, UUID(order_id), uuid4().hex, 6_500_125, "VND")
        db.get_one(Appointment, UUID(order_id)).state = "collected"
    cancel = {"revision": client.get(path).json()["revision"]}
    refused = client.post(f"{path}/cancel", headers=key, json=cancel)
    assert refused.status_code == 409, refused.text
    assert client.get(path).json()["refunds"] == []


def test_a_sent_parcel_cannot_be_cancelled_for_a_refund(
    checkout_data: tuple[TestClient, str, list[int]],
) -> None:
    client, sku, stores = checkout_data
    order_id = create_paid_split_delivery(client, sku, stores)
    with Session(database_engine()) as db, db.begin():
        rows = select(Shipment).where(Shipment.order_id == order_id)
        sent, waiting = db.scalars(rows)
        sent.status, sent.shipped_at = "shipped", database_time(db)
        ids = [str(sent.id), str(waiting.id)]
    before = client.get(f"/api/orders/{order_id}").json()
    for chosen in (ids[:1], ids, [ids[1], ids[1]], []):
        refused = client.post(
            f"/api/orders/{order_id}/cancel",
            headers={**headers, "Idempotency-Key": uuid4().hex},
            json={"revision": before["revision"], "shipment_ids": chosen},
        )
        assert refused.status_code == 409, refused.text
    after = client.get(f"/api/orders/{order_id}").json()
    assert (after["refunds"], after["shipments"]) == ([], before["shipments"])


def test_a_cancelled_transfer_cannot_be_sent(
    checkout_data: tuple[TestClient, str, list[int]],
) -> None:
    client, sku, stores = checkout_data
    body = pay_request(client, sku, 2, pickup_store_id=stores[0])
    key = {**headers, "Idempotency-Key": "move"}
    order_id = client.post("/api/orders", headers=key, json=body).json()["order_id"]
    with Session(database_engine()) as db, db.begin():
        decide_capture(db, UUID(order_id), uuid4().hex, 13_000_250, "VND")
    detail = client.get(f"/api/orders/{order_id}").json()
    move = f"/api/admin/orders/{order_id}/transfers/{detail['transfers'][0]['id']}"
    with TestClient(app, base_url=origin) as admin:
        staff_login(admin, None)
        assert admin.post(f"{move}/receive", headers=headers).status_code == 409
        cancel = {"revision": detail["revision"]}
        done = client.post(f"/api/orders/{order_id}/cancel", headers=key, json=cancel)
        assert done.status_code == 200, done.text
        assert admin.post(f"{move}/dispatch", headers=headers).status_code == 409


def test_a_paid_visit_needs_open_hours_to_move_and_a_no_show_to_be_corrected(
    checkout_data: tuple[TestClient, str, list[int]],
) -> None:
    order_id, start, amount = pay_mixed_workshop(checkout_data)
    with Session(database_engine()) as db, db.begin():
        decide_capture(db, order_id, uuid4().hex, amount, "VND")
        visit = db.scalars(select(Booking).where(Booking.order_id == order_id)).one()
        path = f"bookings/{visit.id}"
    early = {"revision": 2, "starts_at": (start - timedelta(minutes=30)).isoformat()}
    moved = checkout_data[0].post(
        f"/api/{path}/reschedule", headers=headers, json=early
    )
    assert moved.json()["detail"]["code"] == "workshop_unavailable"
    with TestClient(app, base_url=origin) as admin:
        staff_login(admin, None)
        body = {"revision": 2, "reason": "Wrong button"}
        fixed = admin.post(f"/api/admin/{path}/correct", headers=headers, json=body)
        assert fixed.json()["detail"]["code"] == "booking_correction_unavailable"


def test_a_visit_that_has_begun_can_no_longer_be_cancelled(
    checkout_data: tuple[TestClient, str, list[int]], monkeypatch: pytest.MonkeyPatch
) -> None:
    client = checkout_data[0]
    order_id, start, amount = pay_mixed_workshop(checkout_data)
    with Session(database_engine()) as db, db.begin():
        decide_capture(db, order_id, uuid4().hex, amount, "VND")
        visit = db.scalars(select(Booking.id).where(Booking.order_id == order_id)).one()
    before = client.get(f"/api/bookings/{visit}").json()
    fees = (before["no_show_fee_minor"], before["no_show_refund_minor"])
    assert fees == (57_000, 133_000)
    monkeypatch.setattr("tori.booking_api.database_time", lambda db: start)
    late = client.post(
        f"/api/bookings/{visit}/cancel",
        headers=headers,
        json={"revision": before["revision"]},
    )
    assert late.json()["detail"]["code"] == "booking_not_cancellable"
    after = client.get(f"/api/bookings/{visit}").json()
    assert (after["state"], after["refund_minor"]) == ("booked", 0)


def test_a_booked_pickup_slot_keeps_its_place_and_time(
    checkout_data: tuple[TestClient, str, list[int]],
) -> None:
    client, sku, stores = checkout_data
    slot_id = pickup_slot(stores[0])
    pickup = {"pickup_store_id": stores[0], "pickup_slot_id": slot_id}
    placed = client.post(
        "/api/orders",
        headers={**headers, "Idempotency-Key": "slot"},
        json=pay_request(client, sku, 1, **pickup),
    )
    assert placed.status_code == 201, placed.text
    with Session(database_engine()) as db:
        slot = db.get_one(PickupSlot, slot_id)
        starts, ends = slot.starts_at, slot.ends_at
        edit = {
            "store_id": stores[0],
            "starts_at": starts.isoformat(),
            "ends_at": ends.isoformat(),
            "capacity": 1,
            "closed": False,
            "revision": slot.revision,
        }
    minute = timedelta(minutes=1)
    path = f"/api/admin/pickup-slots/{slot_id}"
    with TestClient(app, base_url=origin) as desk:
        staff_login(desk, stores[0])
        assert desk.put(path, headers=headers, json=edit).status_code == 403
    with TestClient(app, base_url=origin) as admin:
        staff_login(admin, None)
        for change in (
            {"capacity": 0},
            {"closed": True},
            {"store_id": stores[1]},
            {"starts_at": (starts + minute).isoformat()},
            {"ends_at": (ends + minute).isoformat()},
        ):
            refused = admin.put(path, headers=headers, json={**edit, **change})
            assert refused.status_code == 409, change
            assert refused.json()["detail"]["code"] == "slot_in_use"
        more = admin.put(path, headers=headers, json={**edit, "capacity": 2})
        assert more.json()["available"] == 1


@pytest.mark.parametrize("delivery", [False, True])
def test_goods_wait_for_their_unfinished_workshop_visit(
    checkout_data: tuple[TestClient, str, list[int]], delivery: bool
) -> None:
    client = checkout_data[0]
    order_id, _, amount = pay_mixed_workshop(checkout_data, delivery=delivery)
    with Session(database_engine()) as db, db.begin():
        decide_capture(db, order_id, uuid4().hex, amount, "VND")
    path = f"/api/admin/orders/{order_id}"
    if delivery:
        [parcel] = client.get(f"/api/orders/{order_id}").json()["shipments"]
        path += f"/shipments/{parcel['id']}/dispatch"
    else:
        path += "/collect"
    with TestClient(app, base_url=origin) as admin:
        staff_login(admin, None)
        body = {"tracking": "TEST"} if delivery else None
        early = admin.post(path, headers=headers, json=body)
    assert early.json()["detail"]["code"] == "goods_needed_by_booking"


def test_a_parcel_is_delivered_only_after_it_was_sent(
    checkout_data: tuple[TestClient, str, list[int]],
) -> None:
    client, sku, stores = checkout_data
    order_id = create_paid_split_delivery(client, sku, stores)
    parcels = client.get(f"/api/orders/{order_id}").json()["shipments"]
    with TestClient(app, base_url=origin) as admin:
        staff_login(admin, None)
        path = f"/api/admin/orders/{order_id}/shipments/{parcels[0]['id']}/deliver"
        early = admin.post(path, headers=headers)
    assert early.json()["detail"]["code"] == "shipment_not_deliverable"
    assert client.get(f"/api/orders/{order_id}").json()["shipments"] == parcels


def test_workshop_hours_change_only_around_the_booked_visits(
    checkout_data: tuple[TestClient, str, list[int]],
) -> None:
    store = checkout_data[2][0]
    order_id, start, amount = pay_mixed_workshop(checkout_data)
    with Session(database_engine()) as db, db.begin():
        decide_capture(db, order_id, uuid4().hex, amount, "VND")
    day = f"{store}/{start.astimezone(local_time).date()}"
    with TestClient(app, base_url=origin) as admin:
        staff_login(admin, None)

        def edit(revision: int, opens: int, closes: int) -> dict[str, Any]:
            body = {"revision": revision, "intervals": [[opens, closes]]}
            changed = admin.put(
                f"/api/admin/workshop/days/{day}", headers=headers, json=body
            )
            return dict(changed.json().get("detail", changed.json()))

        # The visit starts at 08:00, minute 480.
        assert edit(1, 540, 1020)["code"] == "workshop_day_has_bookings"
        assert edit(1, 480, 720) == {"revision": 2, "intervals": [[480, 720]]}
        assert edit(1, 480, 1020)["code"] == "workshop_day_changed"
        kept = admin.get(f"/api/admin/workshop-calendar/{day}").json()
        assert kept["intervals"] == [[480, 720]]


def test_a_new_quantity_replaces_the_old_one_in_the_cart(
    checkout_data: tuple[TestClient, str, list[int]],
) -> None:
    client, sku, _ = checkout_data
    cart = client.get("/api/cart").json()
    for quantity in (1, 2, 1):
        ask = {"checkout_id": cart["checkout_id"], "revision": cart["revision"]}
        client.put(
            f"/api/cart/lines/{sku}",
            headers=headers,
            json={**ask, "quantity": quantity},
        )
        changed = client.get("/api/cart").json()
        assert [line["quantity"] for line in changed["lines"]] == [quantity]
        assert changed["revision"] == cart["revision"] + 1
        cart = changed
