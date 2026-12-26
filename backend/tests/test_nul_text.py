import os
from datetime import date, datetime, time, timedelta

import pytest
import test_checkout
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session
from test_cash import cash_headers, sign_in
from test_checkout import pay_request, pickup_slot, start_guest

from tori.db import database_engine
from tori.demo import seed_demo
from tori.main import app
from tori.models import ReturnPhoto, Store, User, WorkshopDay
from tori.rates import database_time, local_time

checkout_data = test_checkout.checkout_data


@pytest.mark.skipif(
    "TORI_TEST_DATABASE_URL" not in os.environ,
    reason="Requires migrated disposable PostgreSQL",
)
@pytest.mark.parametrize(
    "method,path,body",
    [
        (
            "get",
            "/api/workshop/availability?store_id={store}&day={day}&service=%00",
            None,
        ),
        (
            "post",
            "/api/fit/check",
            {"host_sku": "\x00", "attachment_sku": "x", "interface": "pedal_thread"},
        ),
        ("get", "/api/products/x%00", None),
        ("get", "/api/products/x%00/warranty", None),
        ("get", "/api/products/x%00/reviews", None),
        ("get", "/api/products/x/parts?sku=%00", None),
        ("get", "/api/bench/x%00", None),
    ],
    ids=["workshop", "fit", "product", "warranty", "reviews", "parts", "bench"],
)
def test_nul_in_text_input_is_a_validation_error(
    monkeypatch: pytest.MonkeyPatch, method: str, path: str, body: object
) -> None:
    monkeypatch.setenv("DATABASE_URL", os.environ["TORI_TEST_DATABASE_URL"])
    with Session(database_engine()) as db:
        seed_demo(db)
        db.commit()
        store = db.scalars(select(Store.id).order_by(Store.id)).first()
    client = TestClient(app)
    url = path.format(store=store, day=date.today())
    response = client.request(method, url, json=body)
    assert response.status_code == 422
    assert response.json()["detail"][0]["type"] == "nul_character"


@test_checkout.pytestmark
@pytest.mark.parametrize("kind", ["order", "trade_in", "assessment"])
def test_nul_in_words_that_are_stored_is_a_validation_error(
    checkout_data: tuple[TestClient, str, list[int]], kind: str
) -> None:
    client, sku, stores = checkout_data
    body: dict[str, object]
    if kind == "order":
        store = stores[0]
        slot = pickup_slot(store)
        terms = pay_request(client, sku, 1, pickup_store_id=store, pickup_slot_id=slot)
        path, body = "/api/orders", {**terms, "name": "Buyer\x00"}
    elif kind == "trade_in":
        email = sign_in(client)
        with Session(database_engine()) as db, db.begin():
            owner = db.scalars(select(User.id).where(User.email == email)).one()
            photo = ReturnPhoto(
                owner_id=owner, content=b"jpeg", created_at=database_time(db)
            )
            db.add(photo)
            db.flush()
            photo_id = str(photo.id)
        path = "/api/trade-ins"
        body = {
            "store_id": stores[0],
            "bike": "Escape\x00",
            "condition": "Rides well",
            "photo_ids": [photo_id],
        }
    else:
        with Session(database_engine()) as db, db.begin():
            today = database_time(db).astimezone(local_time).date()
            last = db.scalar(select(func.max(WorkshopDay.day))) or today
            day = max(today, last) + timedelta(days=3)
            db.add(WorkshopDay(store_id=stores[0], day=day, intervals=[[480, 540]]))
        start_guest(client)
        path = "/api/bookings/assessments"
        body = {
            "store_id": stores[0],
            "starts_at": datetime.combine(day, time(8), local_time).isoformat(),
            "service_revision": 1,
            "contact": "buyer\x00@example.test",
        }
    response = client.post(path, headers=cash_headers("nul"), json=body)
    assert response.status_code == 422, response.text
    assert response.json()["detail"][0]["type"] == "nul_character"
