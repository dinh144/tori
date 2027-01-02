import json
import logging
import signal
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from threading import Event
from typing import Any
from uuid import uuid4

import pytest
import stripe
from fastapi import HTTPException

from tori import worker
from tori.payments import (
    CreationRejected,
    ProviderEvent,
    configured_adapter,
    payment_adapter,
)
from tori.stripe_adapter import StripeAdapter


@pytest.fixture
def adapter() -> StripeAdapter:
    return StripeAdapter("sk_test_fixture", "whsec_fixture")


def test_signed_event_only_accepts_recent_test_snapshots(
    adapter: StripeAdapter,
) -> None:
    now = datetime.now(UTC)
    event: dict[str, Any] = {
        "object": "event",
        "id": "evt_fixture",
        "type": "checkout.session.completed",
        "livemode": False,
        "data": {"object": {"id": "cs_test_fixture", "livemode": False}},
    }

    def signed(at: datetime) -> tuple[bytes, str]:
        payload = json.dumps(event)
        header = stripe.WebhookSignature.generate_signature_header(
            payload, "whsec_fixture", int(at.timestamp())
        )
        return payload.encode(), header

    body, header = signed(now)
    assert adapter.verify(body, header, now) == ProviderEvent(
        id="evt_fixture", kind="checkout.session.completed", object_id="cs_test_fixture"
    )
    with pytest.raises(ValueError):
        adapter.verify(body + b" ", header, now)
    for difference in (-301, 301):
        with pytest.raises(ValueError):
            adapter.verify(*signed(now + timedelta(seconds=difference)), now)
    event["data"]["object"]["livemode"] = True
    with pytest.raises(ValueError):
        adapter.verify(*signed(now), now)
    event["data"]["object"]["livemode"] = False
    event["livemode"] = True
    with pytest.raises(ValueError):
        adapter.verify(*signed(now), now)


@pytest.mark.parametrize(
    "key", ["", "sk_live_fixture", "rk_live_fixture", "pk_test_fixture"]
)
def test_rejects_non_test_secret_key(key: str, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("STRIPE_SECRET_KEY", key)
    with pytest.raises(HTTPException) as failure:
        payment_adapter()
    assert failure.value.status_code == 503
    detail: object = failure.value.detail
    assert detail == {"code": "payment_adapter_unavailable"}


def test_stripe_session_state_and_frozen_vnd_request(
    adapter: StripeAdapter, monkeypatch: pytest.MonkeyPatch
) -> None:
    refs = {name: str(uuid4()) for name in ("order_id", "checkout_id", "attempt_id")}
    request = {
        "mode": "payment",
        "ui_mode": "elements",
        "currency": "vnd",
        "allowed_payment_method_types": ["card"],
        "metadata": refs,
        "line_items": [{"quantity": 1, "price_data": {"unit_amount": 100_000}}],
    }
    session: dict[str, Any] = {
        "id": "cs_test_fixture",
        "object": "checkout.session",
        "livemode": False,
        "mode": "payment",
        "ui_mode": "elements",
        "metadata": refs,
        "client_reference_id": refs["order_id"],
        "client_secret": "fixture_secret",
        "currency": "vnd",
        "amount_total": 100_000,
        "status": "open",
        "payment_status": "unpaid",
        "payment_intent": None,
    }
    intent: dict[str, Any] = {
        "id": "pi_fixture",
        "object": "payment_intent",
        "livemode": False,
        "amount": 100_000,
        "amount_received": 0,
        "currency": "vnd",
        "status": "requires_payment_method",
    }

    def create(
        params: dict[str, Any], *, options: dict[str, str]
    ) -> stripe.checkout.Session:
        assert options == {"idempotency_key": "frozen-key"}
        assert params == {
            **request,
            "expand": ["payment_intent"],
            "adaptive_pricing": {"enabled": False},
        }
        return stripe.checkout.Session.construct_from(session, "sk_test_fixture")

    def retrieve(session_id: str, params: dict[str, Any]) -> stripe.checkout.Session:
        assert session_id == session["id"] and params == {"expand": ["payment_intent"]}
        return stripe.checkout.Session.construct_from(session, "sk_test_fixture")

    monkeypatch.setattr(adapter.client.v1.checkout.sessions, "create", create)
    monkeypatch.setattr(adapter.client.v1.checkout.sessions, "retrieve", retrieve)
    opened = adapter.create(request, "frozen-key")
    assert opened.amount_minor == 100_000 and opened.currency == "VND"
    assert opened.status == "open" and opened.client_secret == "fixture_secret"
    session["payment_intent"] = intent
    for status in ("requires_payment_method", "requires_action"):
        intent["status"] = status
        assert adapter.retrieve(opened.session_id).status == "open"
    session["status"] = "expired"
    expired = adapter.retrieve(opened.session_id)
    assert expired.status == "expired" and not expired.client_secret
    assert not expired.definitive_no_capture
    for status in ("requires_payment_method", "canceled"):
        intent["status"] = status
        assert adapter.retrieve(opened.session_id).definitive_no_capture

    session.update(status="complete", payment_status="paid")
    intent.update(status="succeeded", amount_received=100_000)
    late_open_event = ProviderEvent(
        id="evt_late", kind="checkout.session.expired", object_id=opened.session_id
    )
    assert adapter.observe_event(late_open_event).status == "paid"
    intent["livemode"] = True
    with pytest.raises(ValueError):
        adapter.observe_event(late_open_event)
    intent["livemode"] = False
    session["livemode"] = True
    with pytest.raises(ValueError):
        adapter.retrieve(opened.session_id)


@pytest.mark.parametrize(
    ("status", "error", "definitive"),
    [
        (400, {"code": "amount_too_small", "param": "line_items"}, True),
        (400, {"code": "amount_too_large", "param": "line_items"}, True),
        (400, {"code": "email_invalid", "param": "customer_email"}, True),
        (400, {"param": "allowed_payment_method_types"}, True),
        (400, {"type": "idempotency_error"}, False),
        (400, {"code": "rate_limit"}, False),
        (401, {}, False),
        (404, {"code": "resource_missing"}, False),
        (409, {"type": "idempotency_error"}, False),
        (429, {"code": "lock_timeout"}, False),
        (500, {"type": "api_error"}, False),
    ],
)
def test_only_a_validation_error_rules_out_creation(
    adapter: StripeAdapter,
    monkeypatch: pytest.MonkeyPatch,
    status: int,
    error: dict[str, str],
    definitive: bool,
) -> None:
    def respond(*args: object, **kwargs: object) -> tuple[str, int, dict[str, str]]:
        body = {"error": {"type": "invalid_request_error", "message": "No", **error}}
        return json.dumps(body), status, {"stripe-should-retry": "false"}

    monkeypatch.setattr(stripe.RequestsClient, "request", respond)
    with pytest.raises(CreationRejected if definitive else OSError):
        adapter.create({"currency": "vnd"}, "frozen-key")


@pytest.mark.parametrize(
    "read",
    [
        lambda adapter: adapter.create({"currency": "vnd"}, "key"),
        lambda adapter: adapter.find(uuid4()),
        lambda adapter: adapter.retrieve("cs_test_fixture"),
        lambda adapter: adapter.observe_event(
            ProviderEvent(id="evt", kind="payment_intent.succeeded", object_id="pi")
        ),
        lambda adapter: adapter.observe_event(
            ProviderEvent(id="evt", kind="checkout.session.completed", object_id="cs")
        ),
        lambda adapter: adapter.check_charge("pi_fixture"),
        lambda adapter: adapter.submit("pi_fixture", 1, "key"),
        lambda adapter: adapter.refund_event_intent("charge.refunded", "ch"),
        lambda adapter: adapter.refund_event_intent("charge.dispute.created", "dp"),
        lambda adapter: adapter.refund_event_intent("refund.updated", "re"),
    ],
)
@pytest.mark.parametrize(
    "body", [{}, {"livemode": False}, {"object": "list", "livemode": False}]
)
def test_malformed_responses_are_always_value_errors(
    adapter: StripeAdapter,
    monkeypatch: pytest.MonkeyPatch,
    read: Callable[[StripeAdapter], object],
    body: dict[str, object],
) -> None:
    def respond(*args: object, **kwargs: object) -> tuple[str, int, dict[str, str]]:
        return json.dumps(body), 200, {}

    monkeypatch.setattr(stripe.RequestsClient, "request", respond)
    with pytest.raises(ValueError):
        read(adapter)


def test_malformed_expiry_response_is_a_value_error(
    adapter: StripeAdapter, monkeypatch: pytest.MonkeyPatch
) -> None:
    def respond(*args: object, **kwargs: object) -> tuple[str, int, dict[str, str]]:
        return "{}", 200, {}

    monkeypatch.setattr(stripe.RequestsClient, "request", respond)
    with pytest.raises(ValueError):
        adapter.expire("cs_test_fixture")


def test_worker_loop_outlives_an_unexpected_error(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class NoWait(Event):
        def wait(self, timeout: float | None = None) -> bool:
            return self.is_set()

    ticks: list[int] = []

    def tick(*args: object, **kwargs: object) -> None:
        ticks.append(1)
        if len(ticks) == 1:
            raise AttributeError("unexpected")
        signal.raise_signal(signal.SIGTERM)

    monkeypatch.setenv("STRIPE_SECRET_KEY", "sk_test_fixture")
    monkeypatch.delenv("STRIPE_LOG", raising=False)
    monkeypatch.setenv("DATABASE_URL", "postgresql+psycopg://unused")
    monkeypatch.setattr(worker, "Event", NoWait)
    monkeypatch.setattr(worker, "payment_tick", tick)
    previous = {
        name: signal.getsignal(name) for name in (signal.SIGTERM, signal.SIGINT)
    }
    try:
        assert worker.main() == 0
    finally:
        for name, handler in previous.items():
            signal.signal(name, handler)
    assert len(ticks) == 2


@pytest.mark.parametrize("level", ["debug", "info"])
def test_sdk_logging_never_prints_provider_bodies(
    level: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert logging.getLogger("stripe").level == logging.WARNING
    monkeypatch.setenv("STRIPE_SECRET_KEY", "sk_test_fixture")
    monkeypatch.setenv("DATABASE_URL", "postgresql+psycopg://unused")
    monkeypatch.setenv("STRIPE_LOG", level)
    configured_adapter.cache_clear()
    with pytest.raises(HTTPException) as failure:
        payment_adapter()
    assert failure.value.status_code == 503

    def unreachable(*args: object, **kwargs: object) -> None:
        raise AssertionError("The worker started with SDK logging on")

    monkeypatch.setattr(worker, "payment_tick", unreachable)
    assert worker.main() == 1


def test_partial_refund_replays_the_same_idempotency_key(
    adapter: StripeAdapter, monkeypatch: pytest.MonkeyPatch
) -> None:
    refunds = adapter.client.v1.refunds
    sent: list[str] = []

    def create(params: dict[str, Any], *, options: dict[str, str]) -> stripe.Refund:
        assert params == {
            "payment_intent": "pi_fixture",
            "amount": 17_500,
            "metadata": {"tori_refund_key": "refund-1"},
        }
        sent.append(options["idempotency_key"])
        return stripe.Refund.construct_from(
            {
                "id": "re_fixture",
                "object": "refund",
                "created": 1_767_225_599,
                "payment_intent": "pi_fixture",
                "amount": 17_500,
                "status": "succeeded",
                "metadata": params["metadata"],
            },
            "sk_test_fixture",
        )

    monkeypatch.setattr(refunds, "create", create)
    first = adapter.submit("pi_fixture", 17_500, "refund-1")
    repeated = adapter.submit("pi_fixture", 17_500, "refund-1")
    assert first == repeated and first.key == "refund-1"
    assert first.status == "succeeded" and first.amount_minor == 17_500
    assert first.created == datetime(2025, 12, 31, 23, 59, 59, tzinfo=UTC)
    assert sent == ["refund-1", "refund-1"]


def test_check_charge_verifies_capture_refunds_and_disputes(
    adapter: StripeAdapter, monkeypatch: pytest.MonkeyPatch
) -> None:
    def make_intent(amount_received: int, *, disputed: bool) -> stripe.PaymentIntent:
        return stripe.PaymentIntent.construct_from(
            {
                "id": "pi_fixture",
                "object": "payment_intent",
                "livemode": False,
                "status": "succeeded",
                "currency": "vnd",
                "amount_received": amount_received,
                "latest_charge": {
                    "id": "ch_fixture",
                    "object": "charge",
                    "livemode": False,
                    "payment_intent": "pi_fixture",
                    "captured": True,
                    "currency": "vnd",
                    "amount_captured": 100_000,
                    "disputed": disputed,
                },
            },
            "sk_test_fixture",
        )

    def make_list(
        rows: list[dict[str, Any]], url: str, *, has_more: bool = False
    ) -> stripe.ListObject[Any]:
        return stripe.ListObject.construct_from(
            {"object": "list", "url": url, "data": rows, "has_more": has_more},
            "sk_test_fixture",
        )

    refund_page_1 = make_list(
        [
            {
                "id": "re_1",
                "object": "refund",
                "created": 1_767_225_599,
                "payment_intent": "pi_fixture",
                "amount": 25_000,
                "status": "succeeded",
                "metadata": {"tori_refund_key": "k1"},
            }
        ],
        "/v1/refunds",
        has_more=True,
    )
    refund_page_2 = make_list(
        [
            {
                "id": "re_2",
                "object": "refund",
                "created": 1_767_225_599,
                "payment_intent": "pi_fixture",
                "amount": 10_000,
                "status": "pending",
                "metadata": {"tori_refund_key": "k2"},
            }
        ],
        "/v1/refunds",
    )
    won = {
        "id": "dp_won",
        "object": "dispute",
        "charge": "ch_fixture",
        "payment_intent": "pi_fixture",
        "status": "won",
        "is_charge_refundable": True,
    }
    non_refundable = {
        "id": "dp_locked",
        "object": "dispute",
        "charge": "ch_fixture",
        "payment_intent": "pi_fixture",
        "status": "won",
        "is_charge_refundable": False,
    }

    current_intent = make_intent(99_999, disputed=False)
    current_disputes: list[dict[str, Any]] = []

    def retrieve_intent(intent_id: str, params: dict[str, Any]) -> stripe.PaymentIntent:
        assert intent_id == "pi_fixture" and params == {"expand": ["latest_charge"]}
        return current_intent

    def list_refunds(params: dict[str, Any]) -> stripe.ListObject[Any]:
        assert params == {"charge": "ch_fixture", "limit": 100}
        return refund_page_1

    def list_disputes(params: dict[str, Any]) -> stripe.ListObject[Any]:
        assert params == {"charge": "ch_fixture", "limit": 100}
        return make_list(current_disputes, "/v1/disputes")

    def next_page(*args: object, **kwargs: object) -> tuple[str, int, dict[str, str]]:
        return json.dumps(refund_page_2.to_dict()), 200, {}

    monkeypatch.setattr(adapter.client.v1.payment_intents, "retrieve", retrieve_intent)
    monkeypatch.setattr(adapter.client.v1.refunds, "list", list_refunds)
    monkeypatch.setattr(adapter.client.v1.disputes, "list", list_disputes)
    monkeypatch.setattr(stripe.RequestsClient, "request", next_page)

    with pytest.raises(ValueError, match="Unexpected Stripe Charge"):
        adapter.check_charge("pi_fixture")

    current_intent = make_intent(100_000, disputed=True)
    current_disputes = []
    empty_disputes = adapter.check_charge("pi_fixture")
    assert empty_disputes.intent_id == "pi_fixture"
    assert empty_disputes.currency == "VND"
    assert empty_disputes.captured_minor == 100_000
    assert empty_disputes.dispute_open is True
    assert [
        (r.id, r.key, r.amount_minor, r.status) for r in empty_disputes.refunds
    ] == [
        ("re_1", "k1", 25_000, "succeeded"),
        ("re_2", "k2", 10_000, "pending"),
    ]

    current_disputes = [won, non_refundable]
    assert adapter.check_charge("pi_fixture").dispute_open is True

    current_disputes = [won]
    assert adapter.check_charge("pi_fixture").dispute_open is False
