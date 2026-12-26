import asyncio
import json
import os
from collections.abc import Iterator
from contextlib import aclosing
from datetime import timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from tori.db import database_engine
from tori.demo import seed_demo
from tori.main import app
from tori.models import (
    Booking,
    Inventory,
    Store,
    Variant,
    WorkshopDay,
    unverified_lot,
)
from tori.public_stock import stock_events
from tori.rates import database_time, local_time

pytestmark = pytest.mark.skipif(
    "TORI_TEST_DATABASE_URL" not in os.environ,
    reason="Set TORI_TEST_DATABASE_URL to a migrated disposable PostgreSQL database",
)


def test_stock_scope_and_atomic_stream(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DATABASE_URL", os.environ["TORI_TEST_DATABASE_URL"])
    sku = "TORI-GIANT-ESCAPE-DISC-2-3"
    with Session(database_engine()) as db:
        seed_demo(db)
        variant = db.scalar(select(Variant).where(Variant.sku == sku))
        store = db.scalar(select(Store).where(Store.code == "hcmc"))
        assert variant is not None and store is not None
        variant_id, store_id = variant.id, store.id
        db.commit()

    client = TestClient(app)
    pickup = client.get("/api/stores").json()
    assert any(row["id"] == store_id and row["code"] == "hcmc" for row in pickup)
    directory = client.get("/api/stock/stores", params={"locale": "en"}).json()
    assert directory[0]["name"] == next(
        row["name_en"] for row in pickup if row["id"] == store_id
    )
    assert [store["code"] for store in directory] == [
        "hcmc",
        "hanoi",
    ]
    assert client.get("/api/stock", params={"store": "private"}).status_code == 422
    # Text that no database holds is bad input, not a stock that cannot be read.
    nul = client.get("/api/stock", params={"store": "hcmc", "sku": "0\0"})
    assert nul.status_code == 422

    async def verify_stream() -> None:
        async with aclosing(stock_events("hcmc", "en", sku)) as stream:
            first = await asyncio.wait_for(anext(stream), timeout=4)
            assert "event: snapshot" in first
            initial = json.loads(first.split("data: ", 1)[1])["entries"][0]
            assert set(initial) == {"name", "sku", "options", "available", "revision"}
            assert set(initial["options"]) == {"size", "finish"}
            other = client.get(
                "/api/stock", params={"store": "hanoi", "sku": sku}
            ).json()
            with Session(database_engine()) as db:
                lot = Inventory(
                    store_id=store_id,
                    variant_id=variant_id,
                    lot="public-stock-test",
                    on_hand=3,
                    held=1,
                )
                db.add(lot)
                db.flush()
                assert client.get(
                    "/api/stock", params={"store": "hcmc", "sku": sku, "locale": "en"}
                ).json()["entries"] == [initial]
                db.commit()
                try:
                    payload = await asyncio.wait_for(anext(stream), timeout=4)
                    item = json.loads(payload.split("data: ", 1)[1])["entries"][0]
                    assert item["available"] == initial["available"] + 2
                    assert item["revision"] == initial["revision"] + 1
                    assert (
                        client.get(
                            "/api/stock", params={"store": "hanoi", "sku": sku}
                        ).json()["entries"]
                        == other["entries"]
                    )
                finally:
                    db.delete(lot)
                    db.commit()
                payload = await asyncio.wait_for(anext(stream), timeout=4)
                item = json.loads(payload.split("data: ", 1)[1])["entries"][0]
                assert item["available"] == initial["available"]
                assert item["revision"] == initial["revision"] + 2

    asyncio.run(verify_stream())

    with Session(database_engine()) as db:
        variant = db.get(Variant, variant_id)
        assert variant is not None
        original = variant.archived
        variant.archived = True
        db.commit()
        try:
            assert (
                client.get("/api/stock", params={"store": "hcmc", "sku": sku}).json()[
                    "entries"
                ]
                == []
            )
        finally:
            variant.archived = original
            db.commit()

    with Session(database_engine()) as db:
        stock = db.get(Inventory, (store_id, variant_id, unverified_lot))
        assert stock is not None and stock.held == 0


@pytest.fixture
def shop(monkeypatch: pytest.MonkeyPatch) -> Iterator[TestClient]:
    monkeypatch.setenv("DATABASE_URL", os.environ["TORI_TEST_DATABASE_URL"])
    with Session(database_engine()) as db:
        seed_demo(db)
        db.commit()
    yield TestClient(app)


def test_stores_tell_their_place_and_the_hours_of_a_week(shop: TestClient) -> None:
    with Session(database_engine()) as db:
        today = database_time(db).astimezone(local_time).date()
        store_id = db.scalars(select(Store.id).where(Store.code == "hanoi")).one()
        # Other tests leave bookings behind, and a booked day cannot be removed.
        booked = set(
            db.scalars(select(Booking.day).where(Booking.store_id == store_id))
        )
        week = [today + timedelta(days=ahead) for ahead in range(7)]
        days = [day for day in week[1:] if day not in booked][:3]
        kept = [
            (row.day, row.intervals, row.revision)
            for row in db.scalars(
                select(WorkshopDay).where(
                    WorkshopDay.store_id == store_id, WorkshopDay.day.in_(days)
                )
            )
        ]
        remove = delete(WorkshopDay).where(
            WorkshopDay.store_id == store_id, WorkshopDay.day.in_(days)
        )
        db.execute(remove)
        split = [[480, 690], [780, 1020]]
        db.add(WorkshopDay(store_id=store_id, day=days[0], intervals=split))
        db.add(WorkshopDay(store_id=store_id, day=days[1], intervals=[]))
        db.commit()
        try:
            saigon, hanoi = shop.get("/api/stock/stores").json()
            assert (saigon["code"], hanoi["code"]) == ("hcmc", "hanoi")
            assert saigon["area"] == "Phường Bến Thành"
            assert hanoi["area"] == "Phường Hoàn Kiếm"
            west, south, east, north = hanoi["bounds"]
            assert west < hanoi["place"][0] < east and south < hanoi["place"][1] < north
            assert [day["day"] for day in hanoi["days"]] == [
                day.isoformat() for day in week
            ]
            planned = {day["day"]: day["intervals"] for day in hanoi["days"]}
            # Open in two parts, closed, and a day nobody has planned.
            assert [planned[day.isoformat()] for day in days] == [split, [], None]
        finally:
            db.execute(remove)
            db.add_all(
                WorkshopDay(
                    store_id=store_id, day=day, intervals=intervals, revision=revision
                )
                for day, intervals, revision in kept
            )
            db.commit()


def test_stock_search_answers_in_words_for_both_stores(shop: TestClient) -> None:
    sku = "TORI-GIANT-ESCAPE-DISC-2-3"
    with Session(database_engine()) as db:
        variant = db.scalars(select(Variant).where(Variant.sku == sku)).one()
        shelves = {
            store.code: lot
            for store, lot in db.execute(
                select(Store, Inventory)
                .join(Inventory, Inventory.store_id == Store.id)
                .where(
                    Inventory.variant_id == variant.id, Inventory.lot == unverified_lot
                )
            )
        }
        kept = {code: lot.on_hand for code, lot in shelves.items()}
        shelves["hcmc"].on_hand, shelves["hanoi"].on_hand = 1, 0
        db.commit()
        try:
            one = shop.get("/api/stock/search", params={"sku": sku}).json()
            assert one["total"] == 1
            (bike,) = one["products"]
            assert (bike["slug"], bike["finish"]) == (
                "giant-escape-disc-2",
                variant.options["finish"],
            )
            assert bike["sizes"] == [
                {
                    "size": variant.options["size"],
                    "stores": {"hcmc": "few", "hanoi": "none"},
                }
            ]
            shelves["hcmc"].on_hand = 2
            db.commit()
            again = shop.get("/api/stock/search", params={"sku": sku}).json()
            assert again["products"][0]["sizes"][0]["stores"]["hcmc"] == "in_stock"
        finally:
            for code, lot in shelves.items():
                lot.on_hand = kept[code]
            db.commit()


def test_stock_search_reads_names_kinds_and_sizes(shop: TestClient) -> None:
    def search(**params: str | int | list[str]) -> dict[str, Any]:
        answer = shop.get("/api/stock/search", params=params)
        assert answer.status_code == 200
        # The words say enough: no codes and no counts leave the shop here.
        assert "TORI-" not in answer.text and "available" not in answer.text
        found: dict[str, Any] = answer.json()
        return found

    talon = search(q="  TALON giant 1 ")
    assert [product["slug"] for product in talon["products"]] == ["giant-talon-1"]
    assert talon["products"][0]["finish"] is None
    assert len(talon["sizes"]) > 1
    size = talon["sizes"][0]
    chosen = search(q="talon 1", size=[size, "no such size"])
    assert [row["size"] for row in chosen["products"][0]["sizes"]] == [size]
    # The other sizes can still be chosen.
    assert chosen["sizes"] == talon["sizes"]
    # The kind of thing, typed without accents.
    assert search(q="mu bao hiem")["total"] > 1
    assert search(q="50%")["products"] == [] == search(q="TORI-GIANT")["products"]
    first, second = search(q="giant"), search(q="giant", offset=10)
    assert len(first["products"]) == 10 and first["total"] == second["total"] > 10
    assert not {row["slug"] for row in first["products"]} & {
        row["slug"] for row in second["products"]
    }
    for params in ({}, {"q": "   "}, {"q": "a" * 81}):
        assert shop.get("/api/stock/search", params=params).status_code == 422
