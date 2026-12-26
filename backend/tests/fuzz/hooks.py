"""Schemathesis hooks for the api-fuzz job: who must be refused where.

Guests and customers are refused on staff operations, store staff on admin-only ones,
and everybody on what belongs to another customer.
Loaded with SCHEMATHESIS_HOOKS=tests.fuzz.hooks. Both sets come from the routes
themselves, not from a list kept by hand; test_hooks.py fails when a route loses its guard.
"""

import inspect
import re
from collections.abc import Callable, Iterator
from random import Random
from typing import Any

import schemathesis
from fastapi.dependencies.models import Dependant
from fastapi.routing import APIRoute
from hypothesis import strategies as st
from hypothesis.strategies import SearchStrategy
from sqlalchemy import text
from sqlalchemy.exc import DataError

from tori import admin, journal
from tori.checkout import unwritten_cart
from tori.db import database_engine
from tori.main import app

customers = {  # tests/fuzz/auth.json
    "alice": "rewards-desktop@example.test",
    "bob": "rewards-phone@example.test",
}
admin_guards = {admin.administrator, journal.administrator}
guards = {admin.operator, *admin_guards}
# Role checks made inside an endpoint instead of in a dependency.
inline_guard = re.compile(
    r"staff_user\(|admin_setting\(|not person\.operator|person\.role != \"admin\""
)
inline_admin_guard = re.compile(
    r"admin_only=True|admin_setting\(|\.role != \"admin\":\n +raise "
)
# Refused before any data is read: no role (401, 403), or a request the route cannot
# take at all (unparsable body 400, wrong method 405, body size 413, media type 415, 422).
refusals = {400, 401, 403, 405, 413, 415, 422}


def routes(items: list[Any], prefix: str = "") -> Iterator[tuple[str, APIRoute]]:
    # The same walk as tests/test_admin_routes.py; FastAPI keeps included routers nested.
    for item in items:
        if isinstance(item, APIRoute):
            yield prefix + item.path, item
        elif router := getattr(item, "original_router", None):
            context = getattr(item, "include_context", None)
            yield from routes(router.routes, prefix + getattr(context, "prefix", ""))


def guarded(dependant: Dependant, by: set[Callable[..., Any]]) -> bool:
    return dependant.call in by or any(
        guarded(dependency, by) for dependency in dependant.dependencies
    )


def operations(by: set[Callable[..., Any]], inline: re.Pattern[str]) -> set[str]:
    return {
        f"{method} {path}"
        for path, route in routes(app.routes)
        if guarded(route.dependant, by)
        or inline.search(inspect.getsource(route.endpoint))
        for method in route.methods or ()
    }


admin_only = operations(admin_guards, inline_admin_guard)
staff_only = operations(guards, inline_guard) | {
    f"{method} {path}"
    for path, route in routes(app.routes)
    if "/admin/" in path
    for method in route.methods or ()
}


@schemathesis.check
def customer_refused_on_staff_operation(ctx: Any, response: Any, case: Any) -> None:
    if case.auth_identity not in customers or case.operation.label not in staff_only:
        return
    if response.status_code not in refusals:
        raise AssertionError(
            f"{case.auth_identity} (customer) got {response.status_code} "
            f"on staff operation {case.operation.label}"
        )


@schemathesis.check
def staff_refused_on_admin_operation(ctx: Any, response: Any, case: Any) -> None:
    if case.auth_identity != "staff" or case.operation.label not in admin_only:
        return
    if response.status_code not in refusals:
        raise AssertionError(
            f"store staff got {response.status_code} "
            f"on admin-only operation {case.operation.label}"
        )


@schemathesis.check
def guest_refused_on_staff_operation(ctx: Any, response: Any, case: Any) -> None:
    """Only for the run without a sign-in."""
    if case.operation.label in staff_only and response.status_code not in refusals:
        raise AssertionError(
            f"a guest got {response.status_code} on {case.operation.label}"
        )


# Who owns the thing that a customer route names. A claimed order is its claimant's.
order_owner = (
    "SELECT coalesce(c.user_id, o.principal) FROM orders o"
    " LEFT JOIN order_claims c ON c.order_id = o.id"
)
owners = {
    "order_id": f"{order_owner} WHERE o.id::text = :id",
    "booking_id": "SELECT coalesce(a.principal, c.user_id, o.principal)"
    " FROM bookings b LEFT JOIN assessments a ON a.booking_id = b.id"
    " LEFT JOIN orders o ON o.id = b.order_id"
    " LEFT JOIN order_claims c ON c.order_id = o.id WHERE b.id::text = :id",
    "trade_in_id": "SELECT user_id FROM trade_ins WHERE id::text = :id",
    "thread_id": "SELECT coalesce(t.customer_id, c.user_id, o.principal)"
    " FROM support_threads t LEFT JOIN orders o ON o.id = t.order_id"
    " LEFT JOIN order_claims c ON c.order_id = o.id WHERE t.id::text = :id",
    "setup_id": "SELECT user_id FROM setups WHERE id::text = :id",
    "review_id": "SELECT author_id FROM reviews WHERE id::text = :id",
    "target": f"{order_owner} JOIN order_lines l ON l.order_id = o.id"
    " JOIN order_units u ON u.line_id = l.id WHERE u.id::text = :id",
}


@schemathesis.check
def only_own_things(ctx: Any, response: Any, case: Any) -> None:
    if response.status_code >= 300 or case.operation.label in staff_only:
        return
    if case.auth_identity in ("staff", "admin"):
        return  # They answer the support threads of everybody.
    for key, query in owners.items():
        if key not in (ids := case.path_parameters or {}):
            continue
        with database_engine().connect() as db:
            owner = db.scalar(text(query), {"id": str(ids[key])})
            me = db.scalar(
                text("SELECT id FROM users WHERE email = :email"),
                {"email": customers.get(case.auth_identity)},
            )
        if owner is not None and owner != me:
            raise AssertionError(
                f"{case.auth_identity or 'a guest'} got {response.status_code} on "
                f"{case.operation.label} of {key} {ids[key]}, which is another person's"
            )


# The stores whose staff may change the thing that a desk route names.
stores = {
    "store_id": "SELECT id FROM stores WHERE id::text = :id",
    "booking_id": "SELECT store_id FROM bookings WHERE id::text = :id",
    "trade_in_id": "SELECT store_id FROM trade_ins WHERE id::text = :id",
    "shipment_id": "SELECT store_id FROM shipments WHERE id::text = :id",
    "transfer_id": "SELECT unnest(ARRAY[source_store_id, destination_store_id])"
    " FROM transfers WHERE id::text = :id",
    "claim_id": "SELECT coalesce(u.pickup_store_id, u.source_store_id)"
    " FROM return_claims c JOIN order_units u ON u.id = c.unit_id"
    " WHERE c.id::text = :id",
    "order_id": "SELECT coalesce(u.pickup_store_id, u.source_store_id)"
    " FROM order_units u JOIN order_lines l ON l.id = u.line_id"
    " WHERE l.order_id::text = :id",
}


@schemathesis.check
def staff_changes_only_own_store(ctx: Any, response: Any, case: Any) -> None:
    if (
        case.auth_identity != "staff"
        or response.status_code >= 300
        or case.operation.method.upper() == "GET"
        or case.operation.label not in staff_only
    ):
        return
    ids = case.path_parameters or {}
    if (key := next((key for key in stores if key in ids), None)) is None:
        return
    with database_engine().connect() as db:
        theirs = set(db.scalars(text(stores[key]), {"id": str(ids[key])}))
        mine = db.scalar(
            text("SELECT store_id FROM users WHERE email = :email"),
            {"email": "aftercare-staff@example.test"},
        )
    if theirs and mine not in theirs:
        raise AssertionError(
            f"staff of store {mine} got {response.status_code} on "
            f"{case.operation.label} of {key} {ids[key]}, which is of {theirs}"
        )


# Random ids only ever meet "not found", so the work behind a route stays untested. From
# here on most requests of the fuzzing phase get ids, revisions and amounts that the
# database holds now and that fit together. The rest of a request stays random.
in_order = {
    "shipment_id": "SELECT order_id, id shipment_id FROM shipments",
    "transfer_id": "SELECT order_id, id transfer_id FROM transfers",
    "claim_id": "SELECT order_id, id claim_id FROM return_claims",
    "refund_id": "SELECT order_id, id refund_id FROM refunds",
    "request_id": "SELECT order_id, id request_id FROM warranty_requests",
    "photo_id": "SELECT order_id, id photo_id FROM return_photos WHERE claim_id IS NOT NULL",
    "trip_id": "SELECT s.order_id, t.id trip_id FROM delivery_trips t JOIN shipments s ON s.id = t.shipment_id",
    "unit_id": "SELECT l.order_id, u.id unit_id FROM order_units u JOIN order_lines l ON l.id = u.line_id",
}
# By the ids of a route in one group; a route with an "action" beside them still fits.
paths: dict[tuple[str, ...], str] = {
    **{("order_id", key): query for key, query in in_order.items()},
    # checkout-fixture.sql writes orders without a quote; the shop never does.
    (
        "order_id",
    ): "SELECT id order_id FROM orders WHERE snapshot->>'quote' IS NOT NULL",
    ("refund_id",): "SELECT id refund_id FROM refunds",
    ("booking_id",): "SELECT id booking_id FROM bookings",
    ("trade_in_id",): "SELECT id trade_in_id FROM trade_ins",
    (
        "trade_in_id",
        "photo_id",
    ): "SELECT trade_in_id, id photo_id FROM return_photos WHERE trade_in_id IS NOT NULL",
    ("unit_id",): "SELECT id unit_id FROM order_units",
    ("target",): "SELECT id target FROM order_units",
    ("evidence_id",): "SELECT id evidence_id FROM hardware_fit_evidence",
    ("review_id",): "SELECT id review_id FROM reviews",
    ("thread_id",): "SELECT id thread_id FROM support_threads",
    ("setup_id",): "SELECT id setup_id FROM setups",
    ("service_id",): "SELECT id service_id FROM cart_services",
    ("proposal_id",): "SELECT id proposal_id FROM cart_proposals",
    ("turn_id",): "SELECT id turn_id FROM assistant_turns",
    ("item_id",): "SELECT id item_id FROM launch_items",
    ("slot_id",): "SELECT id slot_id FROM pickup_slots",
    ("store_id",): "SELECT id store_id FROM stores",
    ("store_id", "day"): "SELECT store_id, day FROM workshop_days",
    ("sku",): "SELECT sku FROM variants WHERE price_vnd IS NOT NULL",
    ("slug",): "SELECT slug FROM products",
    (
        "slug",
        "photo_id",
    ): "SELECT p.slug, f.id photo_id FROM product_photos f JOIN products p ON p.id = f.product_id",
    ("photo_id",): "SELECT id photo_id FROM product_photos",
    ("locality",): "SELECT code locality FROM delivery_localities",
    ("locality", "store_id"): "SELECT locality, store_id FROM delivery_coverage",
    (
        "locality",
        "max_weight_grams",
    ): "SELECT locality, max_weight_grams FROM shipping_weight_bands",
    # Never one of the four people that the run signs in as.
    (
        "user_id",
    ): "SELECT id user_id FROM users WHERE email LIKE '%@demo-activity.test'",
    ("request_id",): "SELECT id request_id FROM account_deletions",
}
# The same name means another thing under another route.
special = {
    "/api/admin/journal/": "SELECT slug FROM journal_posts",
    "/api/admin/services/": "SELECT code FROM services",
    "/api/admin/categories/": "SELECT code FROM product_categories",
    "/api/admin/discount-codes/": "SELECT code FROM discount_codes",
}
# Who holds the revision that a body has to name.
revisions = {
    "booking_id": "SELECT revision FROM bookings WHERE id = :id",
    "trade_in_id": "SELECT revision FROM trade_ins WHERE id = :id",
    "slot_id": "SELECT revision FROM pickup_slots WHERE id = :id",
    "order_id": "SELECT revision FROM orders WHERE id = :id",
    "slug": "SELECT revision FROM products WHERE slug = :id UNION ALL SELECT revision FROM journal_posts WHERE slug = :id",
    "code": "SELECT revision FROM services WHERE code = :id UNION ALL SELECT revision FROM discount_codes WHERE code = :id",
    "locality": "SELECT revision FROM delivery_localities WHERE code = :id",
}
one_of_a_kind = {
    "/api/admin/reward-rules": "SELECT coalesce(max(version), 0) FROM reward_rules",
    "/api/admin/discount-policy": "SELECT revision FROM discount_policy",
}
amounts = {
    "refund_id": "SELECT amount_minor FROM refunds WHERE id = :id",
    "order_id": "SELECT total_minor FROM orders WHERE id = :id",
}
units = "SELECT u.id FROM order_units u JOIN order_lines l ON l.id = u.line_id"
values = {
    "sku": "SELECT sku FROM variants",
    "exchange_sku": "SELECT sku FROM variants",
    "variant_id": "SELECT id FROM variants",
    "store_id": "SELECT id FROM stores",
    "pickup_store_id": "SELECT id FROM stores",
    "slot_id": "SELECT id FROM pickup_slots WHERE starts_at > now()",
    "pickup_slot_id": "SELECT id FROM pickup_slots WHERE starts_at > now()",
    "delivery_locality": "SELECT code FROM delivery_localities",
    "service": "SELECT code FROM services",
    "service_revision": "SELECT revision FROM services",
    "starts_at": "SELECT ((day + time '09:00' + make_interval(mins => 30 * n)) AT TIME ZONE 'Asia/Ho_Chi_Minh')::text FROM workshop_days, generate_series(0, 12) n WHERE day > now()",
    "trade_in_id": "SELECT id FROM trade_ins",
    "quote_id": "SELECT id FROM quotes ORDER BY expires_at DESC LIMIT 50",
    "photo_ids": "SELECT id FROM return_photos WHERE claim_id IS NULL",
    "lot": "SELECT lot FROM inventory",
    "day": "SELECT day FROM workshop_days",
    "category": "SELECT code FROM product_categories",
}


def rows(query: str, **data: object) -> list[dict[str, Any]]:
    ids = {key: str(value) for key, value in data.items()}
    try:
        with database_engine().connect() as db:
            found = db.execute(text(query), ids).mappings().all()
    except DataError:
        if not ids:
            raise
        return []  # A made-up id, like "0" for a UUID: no such row, the shop must refuse it.
    return [
        {
            key: value if isinstance(value, (int, str)) else str(value)
            for key, value in row.items()
        }
        for row in found
    ]


def one(random: Random, query: str, **data: object) -> dict[str, Any] | None:
    found = rows(query, **data)
    # The database gives no fixed order, and one seed should give one run.
    return random.choice(sorted(found, key=repr)) if found else None


def fill_path(random: Random, path: str, ids: dict[str, Any]) -> None:
    names = tuple(key for key in ids if key not in ("action", "kind", "width"))
    query = next(
        (query for start, query in special.items() if path.startswith(start)),
        paths.get(names),
    )
    if query and (row := one(random, query)):
        ids.update(row)


def fill(random: Random, path: str, ids: dict[str, Any], body: dict[str, Any]) -> None:
    order = ids.get("order_id")
    # The cart of the four people of the run: whoever sends this may own it or not.
    cart = one(
        random,
        "SELECT c.checkout_id, c.revision FROM carts c JOIN checkouts o"
        " ON o.id = c.checkout_id JOIN users u ON u.id = o.user_id"
        " WHERE o.is_current AND u.email LIKE 'rewards-%'",
    ) or {"checkout_id": str(unwritten_cart), "revision": 1}
    for key in body:
        if random.random() < 0.2:
            continue
        query, data = values.get(key), {}
        if key == "revision":
            if "checkout_id" in body:
                body.update(cart)
                continue
            holder = next((name for name in revisions if name in ids), None)
            if holder:
                query, data = revisions[holder], {"id": ids[holder]}
            else:
                query = one_of_a_kind.get(path)
        elif key == "amount_minor":
            holder = next((name for name in amounts if name in ids), None)
            if holder:
                query, data = amounts[holder], {"id": ids[holder]}
        elif key in ("unit_ids", "fitted_unit_ids", "unit_id") and order:
            query, data = f"{units} WHERE l.order_id = :id", {"id": order}
        elif key == "shipment_ids" and order:
            query, data = "SELECT id FROM shipments WHERE order_id = :id", {"id": order}
        if query and (row := one(random, query, **data)):
            [value] = row.values()
            body[key] = [value] if key.endswith("_ids") else value


@schemathesis.hook
def flatmap_case(ctx: Any, case: Any) -> SearchStrategy[Any]:
    def realistic(random: Random) -> Any:
        if random.random() < 0.8:
            path, ids = case.operation.path, case.path_parameters or {}
            fill_path(random, path, ids)
            for part in (case.query, case.body):
                if isinstance(part, dict):
                    fill(random, path, ids, part)
        return case

    return st.randoms(use_true_random=False).map(realistic)
