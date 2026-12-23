import asyncio
import json
import os
from collections.abc import AsyncIterator, Iterator
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from datetime import timedelta
from threading import Barrier, Thread
from time import monotonic, sleep
from uuid import uuid4

import httpx2
import pytest
import uvicorn
from fastapi.testclient import TestClient
from sqlalchemy import func, select, text
from sqlalchemy.orm import Session
from test_checkout import checkout_data, headers, pay_request, pickup_slot

from tori import public_stock
from tori.auth import token_hash
from tori.checkout import guest_cookie
from tori.db import database_engine
from tori.demo import seed_demo
from tori.main import app
from tori.models import (
    GuestSession,
    Inventory,
    OrderLine,
    ProductTranslation,
    Variant,
    unverified_lot,
)

__all__ = ["checkout_data"]
pytestmark = pytest.mark.skipif(
    "TORI_TEST_DATABASE_URL" not in os.environ,
    reason="Set TORI_TEST_DATABASE_URL to a migrated disposable PostgreSQL database",
)
from tori.rates import database_time

Goods = tuple[TestClient, str, list[int]]


@pytest.fixture
def server(checkout_data: Goods) -> Iterator[str]:
    """Serve the app over a real socket: TestClient cannot hold streams open."""
    running = uvicorn.Server(
        uvicorn.Config(
            app, host="127.0.0.1", port=0, log_level="warning", access_log=False
        )
    )
    thread = Thread(target=running.run)
    thread.start()
    try:
        deadline = monotonic() + 10
        while not running.started:
            assert thread.is_alive() and monotonic() < deadline
            sleep(0.01)
        port = running.servers[0].sockets[0].getsockname()[1]
        yield f"http://127.0.0.1:{port}"
    finally:
        running.should_exit = True
        thread.join(10)
        public_stock.shared.clear()
        assert not thread.is_alive()


@contextmanager
def buyer(server: str) -> Iterator[httpx2.Client]:
    with httpx2.Client(base_url=server, timeout=20) as client:
        token = uuid4().hex
        with Session(database_engine()) as db, db.begin():
            db.add(
                GuestSession(
                    token_hash=token_hash(token),
                    expires_at=database_time(db) + timedelta(hours=1),
                )
            )
        # The cookie is Secure, so the jar would hold it back on plain HTTP.
        client.headers["Cookie"] = f"{guest_cookie}={token}"
        yield client


def test_two_buyers_over_http_race_for_the_last_item(
    checkout_data: Goods, server: str
) -> None:
    _, sku, stores = checkout_data
    with Session(database_engine()) as db, db.begin():
        variant_id = db.scalar(select(Variant.id).where(Variant.sku == sku))
        elsewhere = db.get(Inventory, (stores[1], variant_id, unverified_lot))
        assert elsewhere is not None
        elsewhere.on_hand = 0
    both = Barrier(2)

    def pay(client: httpx2.Client, body: dict[str, str | int]) -> httpx2.Response:
        both.wait(timeout=5)
        return client.post(
            "/api/orders", headers={**headers, "Idempotency-Key": "race"}, json=body
        )

    with (
        buyer(server) as first,
        buyer(server) as second,
        ThreadPoolExecutor(max_workers=2) as pool,
    ):
        # Each buyer has a pickup time of their own: only the item is scarce.
        bodies = [
            pay_request(
                client,
                sku,
                1,
                pickup_store_id=stores[0],
                pickup_slot_id=pickup_slot(stores[0]),
            )
            for client in (first, second)
        ]
        won, lost = sorted(
            pool.map(pay, (first, second), bodies),
            key=lambda response: response.status_code,
        )
    assert won.status_code == 201, won.text
    assert lost.status_code == 409, lost.text
    with Session(database_engine()) as db:
        stock = db.get(Inventory, (stores[0], variant_id, unverified_lot))
        assert stock is not None and (stock.on_hand, stock.held) == (1, 1)
        assert (
            db.scalar(
                select(func.count()).select_from(OrderLine).where(OrderLine.sku == sku)
            )
            == 1
        )


async def snapshots(lines: AsyncIterator[str]) -> AsyncIterator[dict[str, int]]:
    name = ""
    async for line in lines:
        field, _, value = line.partition(": ")
        if field == "event":
            name = value
        elif field == "data":
            assert name != "unconfirmed"
            if name == "snapshot":
                yield {
                    row["sku"]: row["available"] for row in json.loads(value)["entries"]
                }


def test_hundred_stock_streams_leave_room_for_checkout(
    checkout_data: Goods, server: str
) -> None:
    _, sku, stores = checkout_data
    with Session(database_engine()) as db, db.begin():
        # The full page lists the whole catalogue, as it would for a class.
        seed_demo(db)
        product_id = db.scalar(select(Variant.product_id).where(Variant.sku == sku))
        db.add_all(
            ProductTranslation(
                product_id=product_id, locale=locale, name=sku, description=sku
            )
            for locale in ("vi", "en")
        )

    async def watch(client: httpx2.AsyncClient, number: int, ready: list[int]) -> None:
        params = {
            "store": "hcmc",
            "locale": "vi" if number % 2 else "en",
            **({"sku": sku} if number % 4 < 2 else {}),
        }
        async with client.stream("GET", "/api/stock/events", params=params) as stream:
            seen = snapshots(stream.aiter_lines())
            first = await anext(seen)
            assert first[sku] == 1
            ready.append(number)
            async for current in seen:
                if current[sku] == 0:
                    return

    def order() -> int:
        with buyer(server) as client:
            body = pay_request(
                client,
                sku,
                1,
                pickup_store_id=stores[0],
                pickup_slot_id=pickup_slot(stores[0]),
            )
            return client.post(
                "/api/orders", headers={**headers, "Idempotency-Key": "load"}, json=body
            ).status_code

    def connections() -> int:
        with database_engine().connect() as db:
            count = db.scalar(
                text(
                    "SELECT count(*) FROM pg_stat_activity"
                    " WHERE datname = current_database()"
                )
            )
            assert isinstance(count, int)
            return count

    async def scenario() -> None:
        ready: list[int] = []
        limits = httpx2.Limits(max_connections=None)
        async with (
            httpx2.AsyncClient(base_url=server, timeout=30, limits=limits) as client,
            asyncio.TaskGroup() as streams,
        ):
            for number in range(100):
                streams.create_task(watch(client, number, ready))
            async with asyncio.timeout(20):
                while len(ready) < 100:
                    await asyncio.sleep(0.05)
            assert await asyncio.to_thread(connections) <= 15
            async with asyncio.timeout(20):
                assert await asyncio.to_thread(order) == 201

    asyncio.run(asyncio.wait_for(scenario(), 60))
