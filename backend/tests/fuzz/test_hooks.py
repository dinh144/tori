import os
import subprocess
import sys
from pathlib import Path
from random import Random
from typing import Any

import pytest
from hooks import admin_only, amounts, fill, revisions, staff_only

# The three ways the shop speaks to others: card company, mail and sign-in, exchange rate.
outside = """
import tests.fuzz.st_app
import httpx, stripe
from urllib.request import urlopen

calls = [
    lambda: stripe.StripeClient("sk_test_fixture", max_network_retries=0).v1.refunds.list(),
    lambda: httpx.get("https://tori.example.com"),
    lambda: httpx.get("https://192.0.2.1"),
    lambda: urlopen("https://tori.example.com"),
]
for call in calls:
    try:
        call()
    except Exception as error:
        print("refused", type(error).__name__)
"""


def test_the_fuzzed_shop_reaches_nobody_outside() -> None:
    proxy = "http://127.0.0.1:9"
    done = subprocess.run(
        [sys.executable, "-c", outside],
        check=False,
        cwd=Path(__file__).parents[2],
        env={**os.environ, "HTTPS_PROXY": proxy, "https_proxy": proxy},
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert done.stdout.count("refused") == 4, done.stdout + done.stderr
    assert done.stderr.count("BLOCKED_OUTBOUND") == 4, done.stdout + done.stderr


def test_staff_operations_come_from_the_routes() -> None:
    assert len(staff_only) >= 78
    assert {op for op in staff_only if "/admin/" not in op} == {
        "GET /api/staff/launch/builds",
        "PATCH /api/staff/launch/builds/{build_id}",
        "GET /api/staff/rides",
        "PATCH /api/staff/rides/{ride_id}",
        "POST /api/staff/rides",
        "POST /api/staff/rides/{ride_id}/cancel",
        "GET /api/staff/community",
        "PATCH /api/staff/content/{kind}/{key}",
        "PUT /api/staff/questions/{post_id}/answer",
        "GET /api/support/hours",
        "PUT /api/support/hours",
        "POST /api/support/threads/{thread_id}/claim",
        "POST /api/support/threads/{thread_id}/release",
    }


def test_operations_open_to_store_staff() -> None:
    # A route that loses its admin-only guard shows up here; add one only on purpose.
    # Two of these keep some actions for admins: bookings (correct) and returns.
    assert staff_only - admin_only == {
        "GET /api/admin/bookings/{booking_id}/quote",
        "GET /api/admin/categories",
        "GET /api/admin/counter/{store_id}/items",
        "GET /api/admin/counter/{store_id}/quote",
        "GET /api/admin/counter/{store_id}/sales/{key}",
        "GET /api/admin/csv/export/{kind}",
        "GET /api/admin/desk-stores",
        "GET /api/admin/orders",
        "GET /api/admin/orders/{order_id}",
        "GET /api/admin/orders/{order_id}/receipt",
        "GET /api/admin/orders/{order_id}/return-photos/{photo_id}",
        "GET /api/admin/orders/{order_id}/trips",
        "GET /api/admin/orders/{order_id}/trips/{trip_id}/road",
        "GET /api/admin/orders/{order_id}/warranty",
        "GET /api/admin/payment-reviews",
        "GET /api/admin/pickup-calendar/{store_id}/{day}",
        "GET /api/admin/pickup-queue/{store_id}",
        "GET /api/admin/pre-owned",
        "GET /api/admin/products",
        "GET /api/admin/products/{slug}",
        "GET /api/admin/repair-parts/{store_id}",
        "GET /api/admin/returns",
        "GET /api/admin/stock-balances/{store_id}",
        "GET /api/admin/stock/{store_id}",
        "GET /api/admin/suggestions",
        "GET /api/admin/till/{store_id}",
        "GET /api/admin/trade-ins",
        "GET /api/admin/trade-ins/{trade_in_id}/photos/{photo_id}",
        "GET /api/admin/units/{unit_id}/completed-visits",
        "GET /api/admin/warranty-requests",
        "GET /api/admin/workshop-calendar/{store_id}/{day}",
        "GET /api/admin/workshop/assessments",
        "GET /api/admin/zones",
        "GET /api/staff/launch/builds",
        "PATCH /api/admin/pre-owned/{pre_owned_id}",
        "GET /api/staff/rides",
        "PATCH /api/staff/launch/builds/{build_id}",
        "PATCH /api/staff/rides/{ride_id}",
        "GET /api/staff/community",
        "PATCH /api/staff/content/{kind}/{key}",
        "PUT /api/staff/questions/{post_id}/answer",
        "POST /api/admin/bookings/{booking_id}/payment",
        "POST /api/admin/bookings/{booking_id}/quotes",
        "POST /api/admin/bookings/{booking_id}/repair-work",
        "POST /api/admin/bookings/{booking_id}/{action}",
        "POST /api/admin/counter/{store_id}/sales",
        "POST /api/admin/orders/{order_id}/cash/pickup",
        "POST /api/admin/orders/{order_id}/collect",
        "POST /api/admin/orders/{order_id}/handover",
        "POST /api/admin/orders/{order_id}/ready",
        "POST /api/admin/orders/{order_id}/returns",
        "POST /api/admin/orders/{order_id}/returns/{claim_id}",
        "POST /api/admin/orders/{order_id}/shipments/{shipment_id}/attempt",
        "POST /api/admin/orders/{order_id}/shipments/{shipment_id}/cash",
        "POST /api/admin/orders/{order_id}/shipments/{shipment_id}/deliver",
        "POST /api/admin/orders/{order_id}/shipments/{shipment_id}/dispatch",
        "POST /api/admin/orders/{order_id}/shipments/{shipment_id}/trip",
        "POST /api/admin/orders/{order_id}/trade-in-refusal",
        "POST /api/admin/orders/{order_id}/transfers/{transfer_id}/{action}",
        "POST /api/admin/orders/{order_id}/warranty-requests",
        "POST /api/admin/orders/{order_id}/warranty-requests/{request_id}",
        "POST /api/admin/pre-owned",
        "POST /api/admin/stock/{store_id}",
        "POST /api/admin/till/{store_id}",
        "POST /api/admin/till/{store_id}/{shift_id}/close",
        "POST /api/admin/trade-ins/{trade_in_id}/{action}",
        "POST /api/staff/rides",
        "POST /api/staff/rides/{ride_id}/cancel",
        "POST /api/support/threads/{thread_id}/claim",
        "POST /api/support/threads/{thread_id}/release",
        "PUT /api/admin/orders/{order_id}/units/{unit_id}/serial",
    }


@pytest.mark.skipif(
    "DATABASE_URL" not in os.environ,
    reason="Set DATABASE_URL to a migrated disposable PostgreSQL database",
)
@pytest.mark.parametrize("made_up", ["0", "", "\x00", 0])
@pytest.mark.parametrize(
    ("name", "key"),
    [(name, "revision") for name in revisions]
    + [(name, "amount_minor") for name in amounts]
    + [("order_id", "unit_ids"), ("order_id", "shipment_ids")],
)
def test_a_made_up_id_is_left_for_the_shop_to_refuse(
    name: str, key: str, made_up: str | int
) -> None:
    for seed in range(5):  # One request in five keeps its random body anyway.
        ids, body = {name: made_up}, dict[str, Any]({key: "as sent"})
        fill(Random(seed), "/api/admin/anything", ids, body)
        assert ids == {name: made_up}
        assert body == {key: "as sent"}
