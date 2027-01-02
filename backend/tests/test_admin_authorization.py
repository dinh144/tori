from uuid import UUID, uuid4

import pytest
import test_after_sale
import test_checkout
import test_counter
import test_rewards
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session
from test_abuse_limits import at, book, open_days, visitor
from test_admin import png
from test_admin_routes import routes
from test_cash import cash_headers
from test_checkout import headers, pay_request, staff_login
from test_delivery_trips import hanoi_order, shown_trip, steer
from test_launch import sorry, words
from test_point_offers import offer_terms
from test_pre_owned import create_listing, sample_payload
from test_returns import ask_with_photos, bought, uploaded
from test_warranty import order_units
from test_warranty_photos import ask

from tori.db import database_engine
from tori.main import app
from tori.models import AdminAuditEvent, OrderHistory, Payment, Store
from tori.rates import database_time

pytestmark = test_checkout.pytestmark
checkout_data = test_checkout.checkout_data
shop = test_rewards.shop
photos_as_sent = test_after_sale.photos_as_sent


@pytest.mark.usefixtures("photos_as_sent")
def test_admin_authorization(
    shop: tuple[TestClient, TestClient, str, list[int]],
) -> None:
    buyer, admin, sku, stores = shop
    delivery, shipment, store, other = hanoi_order(buyer, sku, stores)
    start = {"action": "start", "pace": "demo"}
    steer(admin, shipment, action="start", pace="demo")
    pickup = bought((buyer, admin, sku, [store, other]), 2)
    photo = uploaded(buyer, pickup)
    claim = ask_with_photos(buyer, pickup, [photo])
    assert claim.status_code == 201, claim.text
    claim_id = claim.json()["claim_ids"][0]
    warranty = ask(buyer, pickup, unit=1)
    assert warranty.status_code == 201, warranty.text
    request_id = warranty.json()["request_id"]
    trade_photo = buyer.post("/api/trade-in-photos", headers=headers, content=png())
    assert trade_photo.status_code == 201, trade_photo.text
    trade = buyer.post(
        "/api/trade-ins",
        headers=cash_headers(uuid4().hex),
        json={
            "store_id": store,
            "bike": "City",
            "condition": "Good",
            "photo_ids": [trade_photo.json()["id"]],
        },
    )
    assert trade.status_code == 201, trade.text
    trade_id = trade.json()["id"]
    listing = create_listing(admin, sample_payload(store, frame_serial=sku))
    assert listing.status_code == 201, listing.text
    listing_id = listing.json()["id"]
    day = open_days(store, 1)[0]
    with visitor(uuid4().hex) as rider:
        booking = book(rider, store, at(day, 0))
        assert booking.status_code == 201, booking.text
        booking_id = booking.json()["id"]

    with (
        visitor(uuid4().hex) as guest,
        visitor(uuid4().hex) as staff,
        visitor(uuid4().hex) as local,
    ):
        staff_login(staff, other)
        local_id = staff_login(local, store)
        [desk] = staff.get("/api/admin/desk-stores").json()
        assert desk["id"] == other
        stores_before = admin.get("/api/admin/desk-stores")
        assert stores_before.status_code == 200
        original = next(row for row in stores_before.json() if row["id"] == store)
        updated = admin.put(
            f"/api/admin/stores/{store}",
            headers=headers,
            json={
                "address": f"  1 Main Street {uuid4().hex}  ",
                "map_url": "https://maps.google.com/store",
            },
        )
        assert updated.status_code == 200, updated.text
        assert updated.json()["address"].startswith("1 Main Street ")
        assert updated.json()["map_url"] == "https://maps.google.com/store"
        with Session(database_engine()) as db:
            assert (
                db.scalar(
                    select(AdminAuditEvent.id).where(
                        AdminAuditEvent.action == "store.update",
                        AdminAuditEvent.store_id == store,
                    )
                )
                is not None
            )
        assert (
            admin.put(
                f"/api/admin/stores/{store}",
                headers=headers,
                json={"address": "   ", "map_url": None},
            ).status_code
            == 422
        )
        assert (
            admin.put(
                f"/api/admin/stores/{store}",
                headers=headers,
                json={
                    "address": "1 Main Street",
                    "map_url": "https://example.com/" + "a" * 2000,
                },
            ).status_code
            == 422
        )
        for map_url in (
            "http://maps.google.com/store",
            "https://example.com/store",
            "javascript:alert(1)",
        ):
            assert (
                admin.put(
                    f"/api/admin/stores/{store}",
                    headers=headers,
                    json={"address": "1 Main Street", "map_url": map_url},
                ).status_code
                == 422
            )
        assert (
            admin.put(
                "/api/admin/stores/2147483648",
                headers=headers,
                json={"address": "1 Main Street", "map_url": None},
            ).status_code
            == 404
        )
        assert (
            admin.put(
                "/api/admin/stores/2147483647",
                headers=headers,
                json={"address": "1 Main Street", "map_url": None},
            ).status_code
            == 404
        )
        with Session(database_engine()) as db, db.begin():
            row = db.get(Store, store)
            assert row is not None
            row.address = original["address"]
            row.map_url = original["map_url"]
        suggestions = staff.get("/api/admin/suggestions").json()
        test_counter.close_all()
        shift = test_counter.open_till(admin, store)
        sale_key = uuid4().hex
        sale = test_counter.sell(local, store, test_counter.body(sku), sale_key)
        assert sale.status_code == 201, sale.text
        sale_id = sale.json()["order_id"]
        unit = str(order_units(UUID(sale_id))[0].id)
        test_counter.close_till(admin, store, shift, 0)
        assert staff.get("/api/admin/suggestions").json() == suggestions

        test_after_sale.set_stock(sku, store, 0)
        transfer = buyer.post(
            "/api/orders",
            headers=cash_headers(uuid4().hex),
            json=pay_request(buyer, sku, 1, pickup_store_id=store),
        )
        assert transfer.status_code == 201, transfer.text
        transfer_order = transfer.json()["order_id"]
        test_rewards.capture(UUID(transfer_order))
        test_after_sale.set_stock(sku, store, 1)
        transfer_id = buyer.get(f"/api/orders/{transfer_order}").json()["transfers"][0][
            "id"
        ]
        original_payment: tuple[str, str, str | None, str | None]
        with Session(database_engine()) as db, db.begin():
            payment = db.get(Payment, transfer_order)
            assert payment is not None
            original_payment = (
                payment.method,
                payment.state,
                payment.provider_intent_id,
                payment.provider_session_id,
            )
            payment.method = "cash_pickup"
            payment.state = "cash_received"
            payment.provider_intent_id = None
            payment.provider_session_id = None
            db.add(
                OrderHistory(
                    order_id=UUID(transfer_order),
                    operation="collect",
                    actor_id=local_id,
                    recorded_at=database_time(db),
                    details={"store_id": store, "amount_minor": payment.expected_minor},
                )
            )
        source_detail = staff.get(f"/api/admin/orders/{transfer_order}")
        assert source_detail.status_code == 200, source_detail.text
        assert source_detail.json()["cash_receipt"] is None
        with Session(database_engine()) as db, db.begin():
            payment = db.get(Payment, transfer_order)
            assert payment is not None
            payment.method, payment.state = original_payment[:2]
            payment.provider_intent_id, payment.provider_session_id = original_payment[
                2:
            ]

        names = {"name_vi": "City", "name_en": "City"}
        copy = {"name": "City", "description": "Bike"}
        article = {"title": "City", "description": "Bike", "body": "Example"}
        hotspot = {"vi": "Valve", "en": "Valve", "interface": "valve"}
        alt = {"alt_vi": "Bike", "alt_en": "Bike"}
        revision = {"revision": 1}
        reason = {"reason": "Inventory check"}
        slot = {
            "store_id": store,
            "starts_at": at(day, 0),
            "ends_at": at(day, 1),
            "capacity": 2,
        }
        band = {"fee_vnd": 0, "revision": 1}
        refusal = {"action": "refuse", **reason}
        admin_only: dict[str, object] = {
            "GET account-deletions": None,
            "POST account-deletions/{request_id}/confirm": None,
            "POST categories": {**names, "code": "city"},
            "PATCH categories/{code}": names,
            "POST categories/{code}/retire": None,
            "GET audit": None,
            "PUT stores/{store_id}": {
                "address": "1 Main Street",
                "map_url": None,
            },
            "POST products": {
                "slug": sku,
                "kind": "bike",
                "category": "city",
                "vi": copy,
                "en": copy,
            },
            "PATCH products/{slug}": {**revision, "vi": copy, "en": copy},
            "GET brands": None,
            "POST brands": {"code": "city", "name": "City"},
            "PATCH brands/{code}": {**revision, "name": "City"},
            "DELETE brands/{code}": None,
            "POST brands/{code}/retire": None,
            "POST brands/{code}/reactivate": None,
            "GET tags": None,
            "POST tags": {**names, "code": "city"},
            "PATCH tags/{code}": {**names, **revision},
            "DELETE tags/{code}": None,
            "POST tags/{code}/retire": None,
            "POST tags/{code}/reactivate": None,
            "GET size-rules": None,
            "GET bikes/{slug}/size-rules": None,
            "PUT bikes/{slug}/size-rules": {"rules": []},
            "GET bikes/{slug}/hotspots": None,
            "POST bikes/{slug}/hotspots": {**hotspot, "variant_id": 1},
            "PATCH bikes/{slug}/hotspots/{hotspot_id}": hotspot,
            "DELETE bikes/{slug}/hotspots/{hotspot_id}": None,
            "GET products/{slug}/photos": None,
            "POST products/{slug}/photos?alt_vi=Bike&alt_en=Bike": png(),
            "PUT products/{slug}/photos/order": {"previous": [], "ids": []},
            "PATCH products/{slug}/photos/{photo_id}": alt,
            "POST products/{slug}/photos/{photo_id}/retire": None,
            "GET products/{slug}/video": None,
            "PUT products/{slug}/video": {
                "source_url": "https://vimeo.com/123456",
                "title_vi": "City",
                "title_en": "City",
                "rights_record": "Owned",
            },
            "DELETE products/{slug}/video": None,
            "POST csv/import/{kind}/preview": b"store,sku,lot,on_hand,revision\n",
            "POST csv/import/{kind}/apply": b"store,sku,lot,on_hand,revision\n",
            "GET products/{slug}/skus": None,
            "POST products/{slug}/skus": {**revision, "sku": sku},
            "PATCH products/{slug}/skus/{variant_id}": {
                **revision,
                "price_vnd": 100000,
            },
            "GET search-misses": None,
            "GET fit-rules": None,
            "POST fit-rules/{evidence_id}/withdraw": reason,
            "PUT zones/{locality}": {**names, **revision, "active": True},
            "POST pickup-slots": slot,
            "PUT zones/{locality}/{store_id}": {
                **revision,
                "lead_days": 1,
                "service_days": [1],
                "active": True,
            },
            "PUT zones/{locality}/weight-bands/{max_weight_grams}": band,
            "DELETE zones/{locality}/weight-bands/{max_weight_grams}?revision=1": None,
            "PUT pickup-slots/{slot_id}": {**slot, **revision},
            "GET discount-policy": None,
            "PUT discount-policy": {**revision, "cap_bps": 100},
            "GET discount-codes": None,
            "PUT discount-codes/{code}": {
                **revision,
                "kind": "percent",
                "value": 10,
                "stackable": False,
                "active": True,
                "starts_at": at(day, 0),
            },
            "GET price-suggestions": None,
            "PUT price-limits": {
                **revision,
                "max_percent": 10,
                "lowest_vnd": 1000,
                "left_out": [],
            },
            "POST price-suggestions/{slug}": {
                "action": "dismiss",
                "fingerprint": "0" * 64,
            },
            "POST price-decisions/{decision_id}/undo": None,
            "GET bank-transfers": None,
            "POST bank-transfers/{transfer_id}/close": {"outcome": "returned"},
            "POST orders/{order_id}/cash/refunds/{refund_id}/pay": {
                "amount_minor": 1000
            },
            "PUT barcodes": {"sku": sku, "barcode": "12345678"},
            "GET refunds": None,
            "POST refunds/{refund_id}/retry": None,
            "POST refunds/{refund_id}/paid-by-hand": {**reason, "amount_minor": 1000},
            "PUT workshop/days/{store_id}/{day}": {**revision, "intervals": []},
            "GET services": None,
            "PUT services/{code}": {**names, **revision, "minutes": 30, "price_vnd": 0},
            "GET staff-invites": None,
            "POST staff-invites": {
                **reason,
                "email": "desk@example.test",
                "role": "admin",
            },
            "POST staff-invites/{invite_id}/withdraw": None,
            "GET users": None,
            "PUT users/{user_id}/role": {
                **reason,
                "role": "admin",
                "previous_role": "customer",
            },
            "PUT users/{user_id}/lock": {**reason, "locked": True},
            "POST users/{user_id}/two-step/reset": reason,
            "GET revenue": None,
            "GET revenue/report": None,
            "GET reconciliation": None,
            "GET workshop/report": None,
            "POST revenue/ask": {"question": "doanh thu"},
            "GET mail-failures": None,
            "POST mail-failures/retry": {"key": "mail:test", "attempts": 1},
            "GET assistant": None,
            "PATCH assistant": {"enabled": False},
            "GET assistant/turns": None,
            "GET knowledge/gaps": None,
            "POST knowledge/gaps": {"dismiss": [1]},
            "POST knowledge/gaps/{gap_id}": {},
            "GET knowledge/answers": None,
            "GET knowledge/answers/{key}": None,
            "PUT knowledge/answers/{key}": {
                "title_vi": "City",
                "body_vi": "Bikes",
                "published": False,
                "questions": [],
            },
            "POST products/{slug}/description-draft": None,
            "POST products/{slug}/review-summary": {"locale": "en"},
            "GET review-photos/{photo_id}": None,
            "GET reviews": None,
            "GET products/{slug}/reviews": None,
            "PATCH reviews/{review_id}": {**reason, "hidden": True},
            "GET journal": None,
            "GET journal/photos": None,
            "GET journal/posts/{slug}": None,
            "PUT journal/posts/{slug}": {**revision, "vi": article, "en": article},
            "POST journal/posts": {"vi": article, "en": article, "slug": sku},
            "POST journal/posts/{slug}/{action}": revision,
            "GET launch/items": None,
            "POST launch/items": words,
            "POST launch/items/{item_id}/open": None,
            "POST launch/items/{item_id}/close": sorry,
            "PUT launch/items/{item_id}/photo": png(),
            "GET reward-rules": None,
            "POST reward-rules": revision,
            "GET point-offers": None,
            "POST point-offers": offer_terms(),
            "PUT point-offers/{offer_id}": offer_terms(),
            "GET demand-forecast": None,
        }
        store_only: dict[str, object] = {
            "GET csv/export/{kind}?store_id={store_id}": None,
            "POST orders/{order_id}/shipments/{shipment_id}/dispatch": {
                "tracking": sku
            },
            "POST orders/{order_id}/shipments/{shipment_id}/deliver": None,
            "POST orders/{order_id}/transfers/{transfer_id}/{action}": None,
            "POST orders/{order_id}/collect": None,
            "POST orders/{order_id}/ready": None,
            "POST orders/{order_id}/returns": {**reason, "unit_ids": [unit]},
            "POST orders/{order_id}/returns/{claim_id}": {
                **reason,
                "action": "receive",
            },
            "GET orders/{order_id}/return-photos/{photo_id}": None,
            "POST orders/{order_id}/cash/pickup": refusal,
            "POST orders/{order_id}/shipments/{shipment_id}/attempt": refusal,
            "POST orders/{order_id}/shipments/{shipment_id}/cash": refusal,
            "GET till/{store_id}": None,
            "POST till/{store_id}": {"opening_vnd": 0},
            "POST till/{store_id}/{shift_id}/close": {"counted_vnd": 0},
            "GET counter/{store_id}/items?q={slug}": None,
            "GET counter/{store_id}/quote?locale=vi&sku={slug}&quantity=1": None,
            "POST counter/{store_id}/sales": test_counter.body(sku),
            "GET counter/{store_id}/sales/{key}": None,
            "GET orders/{order_id}/receipt": None,
            "GET orders/{order_id}/trips/{trip_id}/road": None,
            "POST orders/{order_id}/shipments/{shipment_id}/trip": start,
            "POST bookings/{booking_id}/quotes": {
                **reason,
                "previous_version": 0,
                "lines": [],
            },
            "GET bookings/{booking_id}/quote": None,
            "GET repair-parts/{store_id}": None,
            "POST bookings/{booking_id}/repair-work": {
                "version": 1,
                "minutes_worked": 0,
                "finished": False,
            },
            "POST bookings/{booking_id}/payment": {"received_minor": 1000},
            "POST bookings/{booking_id}/{action}": revision,
            "GET pickup-queue/{store_id}": None,
            "GET orders?store_id={store_id}": None,
            "GET payment-reviews?store_id={store_id}": None,
            "GET orders/{order_id}": None,
            "GET pickup-calendar/{store_id}/{day}": None,
            "GET workshop-calendar/{store_id}/{day}": None,
            "GET stock-balances/{store_id}": None,
            "GET stock/{store_id}": None,
            "POST stock/{store_id}": {
                **reason,
                **revision,
                "sku": sku,
                "lot": "main",
                "action": "receive",
                "delta": 1,
            },
            "POST orders/{order_id}/handover": {
                "bike_unit_id": unit,
                "unit_id": unit,
                "previous": 0,
                "kind": "inspection",
            },
            "GET units/{unit_id}/completed-visits": None,
            "POST orders/{order_id}/warranty-requests": {
                "unit_id": unit,
                "fault": "Frame",
            },
            "POST orders/{order_id}/warranty-requests/{request_id}": {
                "previous": "requested",
                "status": "accepted",
            },
            "GET orders/{order_id}/warranty": None,
            "PUT orders/{order_id}/units/{unit_id}/serial": {
                "previous": None,
                "serial": sku,
            },
            "GET trade-ins/{trade_in_id}/photos/{photo_id}": None,
            "POST trade-ins/{trade_in_id}/{action}": revision,
            "POST orders/{order_id}/trade-in-refusal": {
                **reason,
                "problem": "not_brought",
                "customer_has_bike": False,
            },
            "POST pre-owned": sample_payload(store, price_vnd=None),
            "PATCH pre-owned/{pre_owned_id}": {**revision, "condition_grade": "good"},
        }
        filtered = {
            "GET workshop/assessments?visit={booking_id}": booking_id,
            "GET desk-stores": store,
            "GET returns": claim_id,
            "GET warranty-requests": request_id,
            "GET trade-ins": trade_id,
            "GET pre-owned": listing_id,
        }
        shared = {
            "GET categories",
            "GET products",
            "GET products/{slug}",
            "GET zones",
            "GET suggestions",
            "GET orders/{order_id}/trips",
        }
        cases = {
            **admin_only,
            **store_only,
            **dict.fromkeys(filtered),
            **dict.fromkeys(shared),
        }
        registered = {
            f"{method} {path.removeprefix('/api/admin/')}"
            for path, route in routes(app.routes)
            if path == "/api/admin" or path.startswith("/api/admin/")
            for method in route.methods or ()
        }
        assert registered == {case.partition("?")[0] for case in cases}
        assert len(registered) == sum(
            map(len, (admin_only, store_only, filtered, shared))
        )

        values = {
            "slug": sku,
            "code": "city",
            "kind": "stock",
            "key": sale_key,
            "locality": "ha-noi",
            "day": day,
            "store_id": store,
            "shift_id": shift,
            "booking_id": booking_id,
            "unit_id": unit,
            "claim_id": claim_id,
            "request_id": request_id,
            "trade_in_id": trade_id,
            "pre_owned_id": listing_id,
            "shipment_id": shipment.rsplit("/", 1)[1],
            "trip_id": shown_trip(shipment),
            "transfer_id": transfer_id,
            "variant_id": 1,
            "hotspot_id": 1,
            "evidence_id": 1,
            "max_weight_grams": 50000,
            "slot_id": 1,
            "decision_id": 1,
            "gap_id": 1,
            "offer_id": 1,
            "item_id": uuid4(),
            "review_id": uuid4(),
            "invite_id": uuid4(),
            "refund_id": uuid4(),
            "user_id": uuid4(),
        }
        action = {
            "bookings": "check-in",
            "orders": "receive",
            "trade-ins": "decline",
            "journal": "publish",
        }
        for case, body in cases.items():
            method, path = case.split()
            order = pickup
            if "/shipments/" in path or "/trips" in path:
                order = delivery
            elif "/transfers/" in path:
                order = UUID(transfer_order)
            elif path.endswith(
                ("/returns", "/receipt", "/handover", "/warranty-requests", "/serial")
            ):
                order = UUID(sale_id)
            url = "/api/admin/" + path.format(
                **values,
                order_id=order,
                action=action.get(path.partition("/")[0]),
                photo_id=trade_photo.json()["id"]
                if path.startswith("trade-ins/")
                else photo,
            )
            request_headers = cash_headers(uuid4().hex)
            if path.startswith("csv/import/"):
                request_headers.update(
                    {"Content-Type": "text/csv", "X-Tori-Preview": "0" * 64}
                )
            for role, client in (
                ("guest", guest),
                ("customer", buyer),
                ("staff", staff),
            ):
                response = client.request(
                    method,
                    url,
                    headers=request_headers,
                    content=body if isinstance(body, bytes) else None,
                    json=None if isinstance(body, bytes) else body,
                )
                context = (case, role, response.status_code)
                if role == "guest":
                    allowed: tuple[int, ...] = (401, 403)
                    assert response.status_code in allowed, context
                elif role == "customer" or case in admin_only:
                    expected: tuple[int, ...] = (403,)
                    assert response.status_code in expected, context
                elif case in store_only:
                    assert response.status_code == 404, context
                    if method == "GET":
                        assert local.get(url).status_code == 200, case
                else:
                    assert response.status_code == 200, context
                    if case in filtered:
                        assert filtered[case] not in {
                            row["id"] for row in response.json()
                        }, context
                    elif path.endswith("/trips"):
                        assert response.json()["deliveries"] == []
                        assert local.get(url).json()["deliveries"]
                    elif path == "products/{slug}":
                        assert [row["store"] for row in response.json()["stock"]] == [
                            desk["name_vi"]
                        ]

        for path, data in (
            (f"bookings/{booking_id}/correct", revision),
            (f"orders/{pickup}/returns/{claim_id}", {**reason, "action": "approve"}),
            (f"trade-ins/{trade_id}/approve", revision),
            ("pre-owned", sample_payload(store)),
        ):
            denied = local.post(
                f"/api/admin/{path}", headers=cash_headers(uuid4().hex), json=data
            )
            assert denied.status_code == 403, path
        assert (
            local.patch(
                f"/api/admin/pre-owned/{listing_id}",
                json={**revision, "lifecycle": "active"},
            ).status_code
            == 403
        )
        dispatch = (
            f"/api/admin/orders/{transfer_order}/transfers/{transfer_id}/dispatch"
        )
        assert local.post(dispatch).status_code == 404
