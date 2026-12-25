import asyncio
from collections.abc import AsyncGenerator
from datetime import datetime
from time import monotonic
from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException, Query, Response
from fastapi.responses import StreamingResponse
from pydantic import BaseModel
from sqlalchemy import and_, func, select, true
from sqlalchemy.exc import DataError, SQLAlchemyError
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from tori.availability import sellable_quantity, sellable_variant
from tori.db import Database, database_engine
from tori.models import (
    Inventory,
    Product,
    ProductTranslation,
    StockPairRevision,
    Store,
    Variant,
)

router = APIRouter()
StoreCode = Literal["hcmc", "hanoi"]
Locale = Literal["vi", "en"]
store_codes: tuple[StoreCode, ...] = ("hcmc", "hanoi")
heartbeat_seconds = 15
poll_seconds = 1


class PublicStore(BaseModel):
    code: str
    name: str
    workshop_path: str = "/workshop"
    pickup_path: str = "/checkout"


class StockEntry(BaseModel):
    sku: str
    name: str
    options: dict[str, str]
    available: int
    revision: int


class StockSnapshot(BaseModel):
    store: str
    server_time: datetime
    entries: list[StockEntry]


@router.get("/stock/stores")
def stores(
    db: Database, response: Response, locale: Locale = "vi"
) -> list[PublicStore]:
    response.headers["Cache-Control"] = "no-store"
    return [
        PublicStore(
            code=store.code, name=store.name_vi if locale == "vi" else store.name_en
        )
        for store in db.scalars(
            select(Store).where(Store.code.in_(store_codes)).order_by(Store.id)
        )
    ]


def snapshot(shop: StoreCode, locale: Locale, sku: str | None) -> StockSnapshot:
    with Session(database_engine()) as db:
        scope = select(Store.id).where(Store.code == shop).cte()
        quantities = (
            select(
                Variant.sku,
                ProductTranslation.name,
                Variant.options,
                func.coalesce(func.sum(sellable_quantity()), 0).label("available"),
                func.coalesce(StockPairRevision.revision, 1).label("revision"),
            )
            .select_from(scope)
            .join(Variant, true())
            .join(Product, Product.id == Variant.product_id)
            .join(
                ProductTranslation,
                and_(
                    ProductTranslation.product_id == Product.id,
                    ProductTranslation.locale == locale,
                ),
            )
            .outerjoin(
                Inventory,
                and_(
                    Inventory.store_id == scope.c.id, Inventory.variant_id == Variant.id
                ),
            )
            .outerjoin(
                StockPairRevision,
                and_(
                    StockPairRevision.store_id == scope.c.id,
                    StockPairRevision.variant_id == Variant.id,
                ),
            )
            .where(sellable_variant())
            .group_by(Variant.id, ProductTranslation.name, StockPairRevision.revision)
        )
        if sku is not None:
            quantities = quantities.where(Variant.sku == sku)
        entries = quantities.subquery()
        rows = db.execute(
            select(func.statement_timestamp(), entries)
            .select_from(scope)
            .outerjoin(entries, true())
            .order_by(entries.c.name, entries.c.sku)
        ).all()
        if not rows:
            raise HTTPException(404, detail={"code": "unknown_store"})
        return StockSnapshot(
            store=shop,
            server_time=rows[0][0],
            entries=[
                StockEntry(
                    sku=sku_value,
                    name=name,
                    options=options,
                    available=available,
                    revision=revision,
                )
                for _, sku_value, name, options, available, revision in rows
                if sku_value is not None
            ],
        )


@router.get("/stock")
def stock(
    store: StoreCode,
    response: Response,
    locale: Locale = "vi",
    sku: Annotated[str | None, Query(min_length=1, max_length=120)] = None,
) -> StockSnapshot:
    response.headers["Cache-Control"] = "no-store"
    try:
        return snapshot(store, locale, sku)
    except DataError:
        raise  # Bad input: main.nul_text answers it.
    except SQLAlchemyError as error:
        raise HTTPException(
            503,
            detail={"code": "stock_unconfirmed"},
            headers={"Cache-Control": "no-store"},
        ) from error


shared: dict[tuple[StoreCode, Locale], tuple[float, asyncio.Task[StockSnapshot]]] = {}


async def shared_snapshot(store: StoreCode, locale: Locale) -> StockSnapshot:
    """Read a store at most once per poll, however many streams are open."""
    started, reading = shared.get((store, locale), (0.0, None))
    if reading is None or (reading.done() and monotonic() - started >= poll_seconds):
        reading = asyncio.create_task(run_in_threadpool(snapshot, store, locale, None))
        shared[store, locale] = monotonic(), reading
    # A buyer who leaves must not cancel the read for the others.
    return await asyncio.shield(reading)


async def stock_events(
    store: StoreCode, locale: Locale, sku: str | None
) -> AsyncGenerator[str, None]:
    previous = None
    sent = monotonic()
    try:
        while True:
            current = await shared_snapshot(store, locale)
            entries = [row for row in current.entries if sku is None or row.sku == sku]
            if previous != entries:
                payload = current.model_copy(update={"entries": entries})
                yield f"retry: 5000\nevent: snapshot\ndata: {payload.model_dump_json()}\n\n"
                previous, sent = entries, monotonic()
            elif monotonic() - sent >= heartbeat_seconds:
                yield "event: heartbeat\ndata: {}\n\n"
                sent = monotonic()
            await asyncio.sleep(poll_seconds)
    except (SQLAlchemyError, HTTPException):
        yield "retry: 5000\nevent: unconfirmed\ndata: {}\n\n"


@router.get("/stock/events")
def events(
    store: StoreCode,
    locale: Locale = "vi",
    sku: Annotated[str | None, Query(min_length=1, max_length=120)] = None,
) -> StreamingResponse:
    return StreamingResponse(
        stock_events(store, locale, sku),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"},
    )
