"""Store staff read and change nothing that belongs to another store."""

from uuid import uuid4

import pytest
import test_checkout
from fastapi.testclient import TestClient
from test_abuse_limits import at, book, open_days, visitor
from test_cash import delivery_order, delivery_zone, sign_in
from test_checkout import set_price, staff_login

pytestmark = test_checkout.pytestmark
checkout_data = test_checkout.checkout_data


# Cash on delivery takes only a cheap accessory.
@pytest.mark.parametrize("checkout_data", ["accessory"], indirect=True)
@pytest.mark.parametrize(
    ("method", "path", "body"),
    [
        ("GET", "/api/admin/stock/{store}", None),
        ("GET", "/api/admin/orders/{order}", None),
        ("POST", "{shipment}/deliver", None),
        (
            "POST",
            "/api/admin/bookings/{booking}/repair-work",
            {"version": 1, "minutes_worked": 0, "used_parts": [], "finished": False},
        ),
    ],
)
def test_staff_are_refused_what_another_store_owns(
    checkout_data: tuple[TestClient, str, list[int]],
    monkeypatch: pytest.MonkeyPatch,
    method: str,
    path: str,
    body: dict[str, object] | None,
) -> None:
    buyer, sku, (own, store) = checkout_data
    monkeypatch.setenv("TORI_CASH_ENABLED", "1")
    sign_in(buyer)
    set_price(sku, 200_000)
    delivery_zone(sku, store)
    order, shipment, _ = delivery_order(buyer, sku)
    with visitor(uuid4().hex) as guest:
        booking = book(guest, store, at(open_days(store, 1)[0], 0)).json()["id"]
    url = path.format(store=store, order=order, shipment=shipment, booking=booking)
    with visitor(uuid4().hex) as clerk, visitor(uuid4().hex) as owner:
        staff_login(clerk, own)
        staff_login(owner, store)
        assert clerk.request(method, url, json=body).status_code == 404
        # The store's own staff get past the check: 200, or 409 for the state it is in.
        assert owner.request(method, url, json=body).status_code in (200, 409)


def test_staff_lists_leave_out_the_other_store(
    checkout_data: tuple[TestClient, str, list[int]],
) -> None:
    _, _, (own, store) = checkout_data
    with visitor(uuid4().hex) as guest:
        booking = book(guest, store, at(open_days(store, 1)[0], 0)).json()["id"]

    def assessments(client: TestClient) -> set[str]:
        # Other tests leave bookings behind, so walk every page.
        seen: list[str] = []
        url = "/api/admin/workshop/assessments"
        while page := client.get(f"{url}?offset={len(seen)}").json():
            seen += [row["id"] for row in page]
        return set(seen)

    with visitor(uuid4().hex) as clerk, visitor(uuid4().hex) as owner:
        staff_login(clerk, own)
        staff_login(owner, store)
        for client, expected in ((clerk, own), (owner, store)):
            listed = client.get("/api/admin/desk-stores").json()
            assert [row["id"] for row in listed] == [expected]
        assert booking not in assessments(clerk)
        assert booking in assessments(owner)
