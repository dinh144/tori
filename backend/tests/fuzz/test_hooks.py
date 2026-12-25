from hooks import admin_only, staff_only


def test_staff_operations_come_from_the_routes() -> None:
    assert len(staff_only) >= 78
    assert {op for op in staff_only if "/admin/" not in op} == {
        "GET /api/support/hours",
        "PUT /api/support/hours",
        "POST /api/support/threads/{thread_id}/claim",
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
        "GET /api/admin/pickup-calendar/{store_id}/{day}",
        "GET /api/admin/pickup-queue/{store_id}",
        "GET /api/admin/products",
        "GET /api/admin/products/{slug}",
        "GET /api/admin/products/{slug}/photos",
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
        "POST /api/admin/stock/{store_id}",
        "POST /api/admin/till/{store_id}",
        "POST /api/admin/till/{store_id}/{shift_id}/close",
        "POST /api/admin/trade-ins/{trade_in_id}/{action}",
        "POST /api/support/threads/{thread_id}/claim",
        "PUT /api/admin/orders/{order_id}/units/{unit_id}/serial",
    }
