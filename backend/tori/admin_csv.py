import csv
import hashlib
import io
import json
from collections import defaultdict
from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from itertools import batched, chain
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, SerializeAsAny
from sqlalchemy import DateTime, cast, select, tuple_
from sqlalchemy.orm import Session

from tori.admin import Operator
from tori.admin_audit import audit_change, changed, product_names
from tori.admin_products import forget_weight_source
from tori.auth import require_origin
from tori.db import Database, LongDatabase
from tori.fulfilment import require_store, staff_user
from tori.models import (
    DeskStockMovement,
    Inventory,
    Order,
    PickupSlot,
    Product,
    Store,
    TillShift,
    User,
    Variant,
    WorkshopDay,
)
from tori.rates import local_time
from tori.staff_desk import order_scope
from tori.staff_operations import most_on_hand, pre_owned_stock_error

router = APIRouter(prefix="/admin/csv")
Export = Literal["products", "stock", "orders", "workshop-days", "pickup-slots"]
Import = Literal["weights", "stock"]
product_columns = (
    "product",
    "kind",
    "lifecycle",
    "sku",
    "archived",
    "weight_grams",
    "revision",
)
weight_columns = ("sku", "weight_grams", "revision")
stock_columns = ("store", "sku", "lot", "on_hand", "revision")
stock_export_columns = (*stock_columns, "held")
limit_bytes = 256 * 1024
limit_rows = 1000
max_integer = 2_147_483_647
max_bigint = 9_223_372_036_854_775_807


def escaped(cell: str) -> bool:
    return cell.startswith(("'", "\t", "\r", "\n")) or cell.lstrip().startswith(
        ("=", "+", "-", "@", "＝", "＋", "－", "＠")
    )


def safe_cell(cell: object) -> object:
    if isinstance(cell, str) and escaped(cell):
        return "'" + cell
    return cell


def literal(cell: str) -> str:
    if cell.startswith("'") and escaped(cell[1:]):
        return cell[1:]
    return cell


def csv_response(
    kind: Export, columns: tuple[str, ...], rows: Iterable[Iterable[object]]
) -> StreamingResponse:
    def content() -> Iterator[str]:
        buffer = io.StringIO(newline="")
        writer = csv.writer(buffer)
        writer.writerow(columns)
        yield "\ufeff" + buffer.getvalue()
        # A piece per row spent seconds on handing over pieces, not on reading rows.
        for some in batched(rows, 1000):
            buffer.seek(0)
            buffer.truncate(0)
            writer.writerows([safe_cell(cell) for cell in row] for row in some)
            yield buffer.getvalue()

    return StreamingResponse(
        content(),
        media_type="text/csv",
        headers={
            "Content-Disposition": f'attachment; filename="tori-{kind}.csv"',
            "Cache-Control": "no-store",
            "X-Content-Type-Options": "nosniff",
        },
    )


@router.get("/export/{kind}")
def export_csv(
    kind: Export,
    db: LongDatabase,
    actor: Operator,
    store_id: Annotated[int | None, Query(gt=0, le=max_integer)] = None,
    start: date | None = None,
    end: date | None = None,
) -> StreamingResponse:
    if store_id is not None:
        require_store(actor, store_id)
        if db.get(Store, store_id) is None:
            raise HTTPException(404, detail={"code": "unknown_store"})
    if actor.role == "staff":
        store_id = actor.store_id
        if store_id is None:
            raise HTTPException(403, detail={"code": "staff_access_required"})
    if (start and end and start > end) or (end and end == date.max):
        raise HTTPException(422, detail={"code": "invalid_date_range"})
    if (start or end) and kind in ("products", "stock"):
        raise HTTPException(422, detail={"code": "date_range_unsupported"})
    first = datetime.combine(start, time.min, local_time) if start else None
    after = (
        datetime.combine(end + timedelta(days=1), time.min, local_time) if end else None
    )

    if kind == "products":
        products = (
            select(
                Product.slug,
                Product.kind,
                Product.lifecycle,
                Variant.sku,
                Variant.archived,
                Variant.weight_grams,
                Variant.revision,
            )
            .outerjoin(Variant, Variant.product_id == Product.id)
            .order_by(Product.slug, Variant.sku)
        )
        if store_id is not None:
            products = products.where(
                Variant.id.in_(
                    select(Inventory.variant_id).where(Inventory.store_id == store_id)
                )
            )
        return csv_response(
            kind,
            product_columns,
            db.execute(products.execution_options(yield_per=1000)),
        )
    if kind == "stock":
        stock = (
            select(
                Store.code,
                Variant.sku,
                Inventory.lot,
                Inventory.on_hand,
                Inventory.revision,
                Inventory.held,
            )
            .select_from(Inventory)
            .join(Store, Store.id == Inventory.store_id)
            .join(Variant, Variant.id == Inventory.variant_id)
            .order_by(Store.code, Variant.sku, Inventory.lot)
        )
        if store_id is not None:
            stock = stock.where(Inventory.store_id == store_id)
        return csv_response(
            kind,
            stock_export_columns,
            db.execute(stock.execution_options(yield_per=1000)),
        )
    if kind == "orders":
        columns: tuple[str, ...] = ("order_id", "state", "placed_at", "fulfilment")
        orders = select(
            Order.id,
            Order.state,
            Order.snapshot["reserved_at"].astext,
            Order.snapshot["quote", "fulfilment"].astext,
        ).order_by(Order.deadline.desc(), Order.id)
        # Order values add up to revenue, which only administrators can see.
        if actor.role == "admin":
            columns = (*columns, "currency", "total_minor")
            orders = orders.add_columns(Order.currency, Order.total_minor)
        if store_id is not None:
            orders = orders.where(order_scope(store_id))
        placed_at = cast(Order.snapshot["reserved_at"].astext, DateTime(timezone=True))
        if first is not None:
            orders = orders.where(placed_at >= first)
        if after is not None:
            orders = orders.where(placed_at < after)
        return csv_response(
            kind, columns, db.execute(orders.execution_options(yield_per=1000))
        )
    if kind == "workshop-days":
        days = (
            select(
                Store.code, WorkshopDay.day, WorkshopDay.intervals, WorkshopDay.revision
            )
            .join(Store, Store.id == WorkshopDay.store_id)
            .order_by(Store.code, WorkshopDay.day)
        )
        if store_id is not None:
            days = days.where(WorkshopDay.store_id == store_id)
        if start is not None:
            days = days.where(WorkshopDay.day >= start)
        if end is not None:
            days = days.where(WorkshopDay.day <= end)
        rows = (
            (store, day, json.dumps(intervals, separators=(",", ":")), revision)
            for store, day, intervals, revision in db.execute(
                days.execution_options(yield_per=1000)
            )
        )
        return csv_response(kind, ("store", "day", "intervals", "revision"), rows)
    slots = (
        select(
            Store.code,
            PickupSlot.starts_at,
            PickupSlot.ends_at,
            PickupSlot.capacity,
            PickupSlot.closed,
            PickupSlot.revision,
        )
        .join(Store, Store.id == PickupSlot.store_id)
        .where(PickupSlot.id.not_in(select(TillShift.slot_id)))
        .order_by(Store.code, PickupSlot.starts_at, PickupSlot.id)
    )
    if store_id is not None:
        slots = slots.where(PickupSlot.store_id == store_id)
    if first is not None:
        slots = slots.where(PickupSlot.starts_at >= first)
    if after is not None:
        slots = slots.where(PickupSlot.starts_at < after)
    return csv_response(
        kind,
        ("store", "starts_at", "ends_at", "capacity", "closed", "revision"),
        db.execute(slots.execution_options(yield_per=1000)),
    )


class CsvError(BaseModel):
    row: int
    code: str


class ColumnsError(CsvError):
    code: str = "invalid_columns"
    expected: tuple[str, ...]
    missing: list[str]


class Change(BaseModel):
    row: int
    sku: str
    store: str | None = None
    lot: str | None = None
    before: str | None
    after: str | None


class Review(BaseModel):
    rows: int
    changes: list[Change]
    errors: list[SerializeAsAny[CsvError]]
    fingerprint: str | None


@dataclass(frozen=True)
class InputRow:
    line: int
    sku: str
    store: str | None
    lot: str | None
    revision: int
    value: int | None


def integer(value: str, minimum: int, maximum: int) -> int:
    if not (1 <= len(value) <= 19 and value.isascii() and value.isdecimal()):
        raise ValueError
    result = int(value)
    if not minimum <= result <= maximum:
        raise ValueError
    return result


def parse_csv(raw: bytes, kind: Import) -> tuple[list[InputRow], list[CsvError], int]:
    rows: list[InputRow] = []
    errors: list[CsvError] = []
    line = count = 0
    seen: set[tuple[str, str | None, str | None]] = set()
    try:
        content = raw.decode("utf-8-sig")
        if "\x00" in content:
            return [], [CsvError(row=1, code="invalid_csv")], 0
        reader = csv.reader(io.StringIO(content, newline=""), strict=True)
        columns = tuple(next(reader, ()))
        allowed = (
            (stock_columns, stock_export_columns)
            if kind == "stock"
            else (weight_columns, product_columns)
        )
        if not any(
            len(candidate) == len(columns) and set(candidate) == set(columns)
            for candidate in allowed
        ):
            expected = min(allowed, key=lambda names: len({*names} ^ {*columns}))
            missing = [name for name in expected if name not in columns]
            return [], [ColumnsError(row=1, expected=expected, missing=missing)], 0
        while True:
            line = reader.line_num + 1
            values = next(reader, None)
            if values is None:
                break
            if not values:
                continue
            count += 1
            if count > limit_rows:
                return [], [CsvError(row=line, code="too_many_rows")], count
            if len(values) != len(columns):
                errors.append(CsvError(row=line, code="invalid_columns"))
                continue
            data = dict(zip(columns, values, strict=True))
            if (
                kind == "weights"
                and "product" in data
                and not data["sku"]
                and not data["weight_grams"]
                and not data["revision"]
            ):
                continue
            sku = literal(data["sku"])
            store = literal(data["store"]) if kind == "stock" else None
            lot = literal(data["lot"]) if kind == "stock" else None
            if not (
                0 < len(sku) <= 200
                and (store is None or 0 < len(store) <= 100)
                and (lot is None or 0 < len(lot) <= 100)
            ):
                errors.append(CsvError(row=line, code="invalid_key"))
                continue
            try:
                revision = integer(data["revision"], 1, max_integer)
                weight = data.get("weight_grams", "")
                value = (
                    integer(data["on_hand"], 0, most_on_hand)
                    if kind == "stock"
                    else integer(weight, 1, max_bigint)
                    if weight
                    else None
                )
            except ValueError:
                errors.append(CsvError(row=line, code="invalid_number"))
                continue
            key = (sku, store, lot)
            if key in seen:
                errors.append(CsvError(row=line, code="duplicate_row"))
                continue
            seen.add(key)
            rows.append(InputRow(line, sku, store, lot, revision, value))
    except (UnicodeDecodeError, csv.Error):
        return [], [CsvError(row=line or 1, code="invalid_csv")], count
    if not count:
        errors.append(CsvError(row=1, code="no_rows"))
    return rows, errors, count


def review_csv(
    db: Session, raw: bytes, kind: Import, *, apply: bool, actor: User
) -> Review:
    rows, errors, count = parse_csv(raw, kind)
    variant_query = (
        select(Variant)
        .where(Variant.sku.in_({row.sku for row in rows}))
        .order_by(Variant.id)
    )
    if apply:
        variant_query = variant_query.with_for_update()
    variants = {variant.sku: variant for variant in db.scalars(variant_query)}
    store_ids: dict[str, int] = {}
    inventory: dict[tuple[int, int, str], Inventory] = {}
    if kind == "stock":
        store_ids = dict(
            db.execute(
                select(Store.code, Store.id).where(
                    Store.code.in_({row.store for row in rows if row.store is not None})
                )
            )
            .tuples()
            .all()
        )
        keys = {
            (store_ids[row.store], variants[row.sku].id, row.lot)
            for row in rows
            if row.store in store_ids and row.sku in variants and row.lot is not None
        }
        if keys:
            stock_query = (
                select(Inventory)
                .where(
                    tuple_(Inventory.store_id, Inventory.variant_id, Inventory.lot).in_(
                        keys
                    )
                )
                .order_by(Inventory.store_id, Inventory.variant_id, Inventory.lot)
            )
            if apply:
                stock_query = stock_query.with_for_update()
            inventory = {
                (stock.store_id, stock.variant_id, stock.lot): stock
                for stock in db.scalars(stock_query)
            }
    changes: list[Change] = []
    stock_rows: dict[int, list[tuple[int, Inventory, int]]] = defaultdict(list)
    weight_updates: list[tuple[Variant, int | None]] = []
    for row in rows:
        variant = variants.get(row.sku)
        if variant is None:
            errors.append(CsvError(row=row.line, code="unknown_sku"))
            continue
        target: Inventory | Variant = variant
        before = variant.weight_grams
        if kind == "stock":
            assert (
                row.store is not None and row.lot is not None and row.value is not None
            )
            store_id = store_ids.get(row.store)
            stock = (
                inventory.get((store_id, variant.id, row.lot))
                if store_id is not None
                else None
            )
            if stock is None:
                errors.append(CsvError(row=row.line, code="unknown_stock"))
                continue
            if row.value < stock.held:
                errors.append(CsvError(row=row.line, code="stock_below_held"))
                continue
            target = stock
            before = stock.on_hand
        if target.revision != row.revision:
            errors.append(CsvError(row=row.line, code="row_changed"))
            continue
        if before == row.value:
            continue
        if row.value is None:
            errors.append(CsvError(row=row.line, code="weight_required"))
            continue
        if target.revision == max_integer:
            errors.append(CsvError(row=row.line, code="revision_exhausted"))
            continue
        changes.append(
            Change(
                row=row.line,
                sku=row.sku,
                store=row.store,
                lot=row.lot,
                before=str(before) if before is not None else None,
                after=str(row.value) if row.value is not None else None,
            )
        )
        if isinstance(target, Inventory):
            assert row.value is not None
            stock_rows[target.variant_id].append((row.line, target, row.value))
        else:
            weight_updates.append((target, row.value))
    for variant_id, edits in stock_rows.items():
        error = pre_owned_stock_error(
            db,
            variant_id,
            [(stock.store_id, value - stock.on_hand) for _, stock, value in edits],
        )
        if error is not None:
            errors.extend(CsvError(row=line, code=error) for line, _, _ in edits)
    if apply and not errors:
        if changes:
            digest = hashlib.sha256(raw).hexdigest()
            audit_change(
                db,
                actor.id,
                "csv.import",
                subject_id=f"{kind}, rows={len(changes)}, sha256={digest}",
                changes={"file": [kind], "rows": [len(changes)]},
            )
        by_id = {variant.id: variant for variant in variants.values()}
        for _, stock, value in chain.from_iterable(stock_rows.values()):
            before, delta = stock.on_hand, value - stock.on_hand
            stock.on_hand = value
            stock.revision += 1
            db.add(
                DeskStockMovement(
                    store_id=stock.store_id,
                    variant_id=stock.variant_id,
                    lot=stock.lot,
                    revision=stock.revision,
                    actor_id=actor.id,
                    action="adjust",
                    delta=delta,
                    reason="CSV stock import",
                )
            )
            audit_change(
                db,
                actor.id,
                "stock.adjust",
                subject_id=stock.variant_id,
                store_id=stock.store_id,
                target=product_names(
                    db,
                    by_id[stock.variant_id].product_id,
                    by_id[stock.variant_id].sku,
                ),
                changes={"on_hand": [before, value], "lot": [stock.lot]},
                reason_ref=f"stock:{stock.revision}:{stock.lot}",
            )
        product_ids = {variant.product_id for variant, _ in weight_updates}
        products = (
            {
                product.id: product
                for product in db.scalars(
                    select(Product)
                    .where(Product.id.in_(product_ids))
                    .order_by(Product.id)
                    .with_for_update()
                )
            }
            if product_ids
            else {}
        )
        for variant, grams in weight_updates:
            weight, variant.weight_grams = variant.weight_grams, grams
            variant.revision += 1
            product = products[variant.product_id]
            forget_weight_source(product, variant.sku)
            audit_change(
                db,
                actor.id,
                "product.edit",
                subject_id=variant.product_id,
                target=product_names(db, variant.product_id, variant.sku),
                changes=changed({"weight_grams": weight}, {"weight_grams": grams}),
            )
    return Review(
        rows=count,
        changes=changes,
        errors=sorted(errors, key=lambda error: error.row),
        fingerprint=None if errors else fingerprint(raw, kind),
    )


def fingerprint(raw: bytes, kind: Import) -> str:
    return hashlib.sha256(kind.encode() + b"\x00" + raw).hexdigest()


async def read_csv(request: Request) -> bytes:
    if (
        request.headers.get("content-type", "").split(";", 1)[0].strip().lower()
        != "text/csv"
    ):
        raise HTTPException(415, detail={"code": "csv_required"})
    raw = bytearray()
    async for chunk in request.stream():
        if len(raw) + len(chunk) > limit_bytes:
            raise HTTPException(413, detail={"code": "csv_too_large"})
        raw.extend(chunk)
    return bytes(raw)


@router.post("/import/{kind}/preview", dependencies=[Depends(require_origin)])
def preview_import(
    kind: Import,
    raw: Annotated[bytes, Depends(read_csv)],
    request: Request,
    db: Database,
) -> Review:
    with db.begin():
        actor = staff_user(request, db, admin_only=True)
        return review_csv(db, raw, kind, apply=False, actor=actor)


@router.post("/import/{kind}/apply", dependencies=[Depends(require_origin)])
def apply_import(
    kind: Import,
    raw: Annotated[bytes, Depends(read_csv)],
    request: Request,
    db: Database,
    reviewed: Annotated[
        str, Header(alias="X-Tori-Preview", min_length=64, max_length=64)
    ],
) -> Review:
    with db.begin():
        actor = staff_user(request, db, admin_only=True)
        if reviewed != fingerprint(raw, kind):
            raise HTTPException(409, detail={"code": "csv_preview_changed"})
        return review_csv(db, raw, kind, apply=True, actor=actor)
