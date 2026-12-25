import asyncio
import json
import os
from contextlib import aclosing

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from tori.db import database_engine
from tori.demo import seed_demo
from tori.main import app
from tori.models import Inventory, Store, Variant, unverified_lot
from tori.public_stock import stock_events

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
