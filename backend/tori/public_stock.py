import asyncio
from collections.abc import AsyncGenerator
from datetime import date, datetime, timedelta
from functools import cache
from time import monotonic
from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException, Query, Response
from fastapi.responses import StreamingResponse
from pydantic import BaseModel
from sqlalchemy import and_, func, select, true
from sqlalchemy.exc import DataError, SQLAlchemyError
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from tori.accents import fold, folded
from tori.availability import StoreCode, sellable_quantity, sellable_variant
from tori.db import Database, database_engine
from tori.delivery_trips import Point, decode, length, routes
from tori.models import (
    Inventory,
    Product,
    ProductCategory,
    ProductTranslation,
    StockPairRevision,
    Store,
    Variant,
    WorkshopDay,
)
from tori.rates import database_time, local_time

router = APIRouter()
Locale = Literal["vi", "en"]
store_codes: tuple[StoreCode, ...] = ("hcmc", "hanoi")
heartbeat_seconds = 15
poll_seconds = 1
page_size = 10
# The last piece of a size: another buyer can take it before you arrive.
few_left = 1


class StoreDay(BaseModel):
    day: date
    # Minutes from midnight; empty is a closed day, none is a day not planned yet.
    intervals: list[tuple[int, int]] | None


class PublicStore(BaseModel):
    code: str
    name: str
    # An approximate point, as on the map of a simulated delivery.
    place: Point
    bounds: tuple[float, float, float, float]
    area: str
    address: str | None
    map_url: str | None
    days: list[StoreDay]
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


Level = Literal["in_stock", "few", "none"]


class SizeStock(BaseModel):
    size: str
    stores: dict[str, Level]


class ProductStock(BaseModel):
    slug: str
    kind: str
    name: str
    # Only when one version was asked for; a search counts all colours together.
    finish: str | None
    sizes: list[SizeStock]


class StockSearch(BaseModel):
    total: int
    # Every size of the products found, also those the chosen size leaves out.
    sizes: list[str]
    products: list[ProductStock]


@cache
def nearest_ward(store: str) -> str:
    places = routes()[store]["places"]
    return min(places, key=lambda ward: length(decode(places[ward])))


@router.get("/stock/stores")
def stores(
    db: Database, response: Response, locale: Locale = "vi"
) -> list[PublicStore]:
    response.headers["Cache-Control"] = "no-store"
    today = database_time(db).astimezone(local_time).date()
    week = [today + timedelta(days=ahead) for ahead in range(7)]
    planned = {
        (row.store_id, row.day): row.intervals
        for row in db.scalars(select(WorkshopDay).where(WorkshopDay.day.in_(week)))
    }
    return [
        PublicStore(
            code=store.code,
            name=store.name_vi if locale == "vi" else store.name_en,
            place=routes()[store.code]["store"],
            bounds=routes()[store.code]["bounds"],
            area=nearest_ward(store.code),
            address=store.address,
            map_url=store.map_url,
            days=[
                StoreDay.model_validate(
                    {"day": day, "intervals": planned.get((store.id, day))}
                )
                for day in week
            ],
        )
        for store in db.scalars(
            select(Store).where(Store.code.in_(store_codes)).order_by(Store.id)
        )
    ]


def level(quantity: int) -> Level:
    return "none" if quantity < 1 else "few" if quantity <= few_left else "in_stock"


@router.get("/stock/search")
def search(
    db: Database,
    response: Response,
    locale: Locale = "vi",
    q: Annotated[str, Query(max_length=80)] = "",
    size: Annotated[list[str] | None, Query(max_length=10)] = None,
    sku: Annotated[str | None, Query(min_length=1, max_length=120)] = None,
    offset: Annotated[int, Query(ge=0, le=10_000)] = 0,
) -> StockSearch:
    """What each store has of the products with these words in their name or kind."""
    response.headers["Cache-Control"] = "no-store"
    words = fold(q).split()
    if not words and sku is None:
        raise HTTPException(422, detail={"code": "search_required"})
    kind_name = ProductCategory.name_vi if locale == "vi" else ProductCategory.name_en
    size_name = func.coalesce(Variant.options["size"].as_string(), "")
    text = folded(ProductTranslation.name + " " + kind_name)
    query = (
        select(
            Product.slug,
            Product.kind,
            ProductTranslation.name,
            size_name,
            Store.code,
            func.min(Variant.options["finish"].as_string()),
            func.coalesce(func.sum(sellable_quantity()), 0),
        )
        .join(Variant, Variant.product_id == Product.id)
        .join(ProductCategory, ProductCategory.code == Product.category)
        .join(ProductTranslation, ProductTranslation.product_id == Product.id)
        .join(Store, Store.code.in_(store_codes))
        .outerjoin(
            Inventory,
            and_(Inventory.store_id == Store.id, Inventory.variant_id == Variant.id),
        )
        .where(
            sellable_variant(),
            ProductTranslation.locale == locale,
            *(text.contains(word, autoescape=True) for word in words),
        )
        .group_by(Product.id, ProductTranslation.name, size_name, Store.id)
        .order_by(ProductTranslation.name, Product.slug, size_name, Store.id)
    )
    if sku is not None:
        query = query.where(Variant.sku == sku)
    found: dict[str, ProductStock] = {}
    sizes: set[str] = set()
    # shortcut: reads every match and then pages, move the page into SQL past some thousand products
    for slug, kind, name, size_value, store, finish, quantity in db.execute(query):
        sizes.add(size_value)
        if size and size_value not in size:
            continue
        product = found.setdefault(
            slug,
            ProductStock(
                slug=slug,
                kind=kind,
                name=name,
                finish=finish if sku is not None else None,
                sizes=[],
            ),
        )
        if not product.sizes or product.sizes[-1].size != size_value:
            product.sizes.append(SizeStock(size=size_value, stores={}))
        product.sizes[-1].stores[store] = level(quantity)
    return StockSearch(
        total=len(found),
        sizes=sorted(sizes - {""}),
        products=list(found.values())[offset : offset + page_size],
    )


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
