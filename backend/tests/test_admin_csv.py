import asyncio
import csv
import hashlib
import io
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta
from threading import Barrier
from typing import cast
from uuid import UUID, uuid4

import pytest
import test_checkout
from fastapi.testclient import TestClient
from httpx import Response
from pydantic import JsonValue
from sqlalchemy import select
from sqlalchemy.orm import Session
from test_checkout import audit_mark, headers, origin, pay_request, staff_login

from tori.admin_csv import (
    csv_response,
    fingerprint,
    limit_bytes,
    limit_rows,
    literal,
    safe_cell,
)
from tori.db import database_engine
from tori.main import app
from tori.models import (
    AdminAuditEvent,
    DeskStockMovement,
    Inventory,
    Order,
    PickupSlot,
    Product,
    Store,
    Variant,
    WorkshopDay,
)
from tori.rates import local_time

pytestmark = test_checkout.pytestmark
checkout_data = test_checkout.checkout_data
csv_headers = {**headers, "Content-Type": "text/csv"}
export = "/api/admin/csv/export"
write = "/api/admin/csv/import"


def rows(content: bytes) -> list[dict[str, str]]:
    assert content.startswith(b"\xef\xbb\xbf")
    return list(csv.DictReader(io.StringIO(content.decode("utf-8-sig"), newline="")))


def encode(values: list[dict[str, str]]) -> bytes:
    buffer = io.StringIO(newline="")
    writer = csv.DictWriter(buffer, fieldnames=list(values[0]))
    writer.writeheader()
    writer.writerows(values)
    return buffer.getvalue().encode("utf-8-sig")


def post_file(
    client: TestClient, path: str, content: bytes, token: str | None = None
) -> Response:
    request_headers = {**csv_headers, **({"X-Tori-Preview": token} if token else {})}
    return cast(
        Response,
        client.post(f"{write}/{path}", content=content, headers=request_headers),
    )


def audited(after: int) -> list[tuple[str, str | None, int | None]]:
    with Session(database_engine()) as db:
        return list(
            db.execute(
                select(
                    AdminAuditEvent.action,
                    AdminAuditEvent.subject_id,
                    AdminAuditEvent.store_id,
                )
                .where(AdminAuditEvent.id > after)
                .order_by(AdminAuditEvent.id)
            ).tuples()
        )


def file_subject(kind: str, content: bytes) -> str:
    return f"{kind}, rows=1, sha256={hashlib.sha256(content).hexdigest()}"


def test_admin_csv_round_trip_stale_batches_and_row_errors(
    checkout_data: tuple[TestClient, str, list[int]],
) -> None:
    _, sku, stores = checkout_data
    first, second = stores
    with Session(database_engine()) as db, db.begin():
        variant_id = db.scalar(select(Variant.id).where(Variant.sku == sku))
        assert variant_id is not None
        db.add(
            Inventory(
                store_id=first, variant_id=variant_id, lot="=lot", on_hand=3, held=2
            )
        )
    with TestClient(app, base_url=origin, client=(uuid4().hex, 5000)) as admin:
        staff_login(admin, None)
        mark = audit_mark()
        exported = admin.get(f"{export}/stock")
        assert (
            exported.status_code == 200
            and exported.headers["cache-control"] == "no-store"
        )
        selected = [
            row
            for row in rows(exported.content)
            if row["sku"] == sku and row["lot"] != "unverified"
        ]
        assert len(selected) == 1 and selected[0]["lot"] == "'=lot"
        original_stock = encode(selected)
        clean = post_file(admin, "stock/preview", original_stock).json()
        assert not clean["errors"] and not clean["changes"]

        valid = encode([{**selected[0], "on_hand": "6"}])
        invalid = encode(
            [{**selected[0], "on_hand": "6"}, {**selected[0], "sku": "missing"}]
        )
        bad = post_file(admin, "stock/preview", invalid).json()
        assert (
            bad["errors"] == [{"row": 3, "code": "unknown_sku"}]
            and bad["fingerprint"] is None
        )
        refused = post_file(
            admin, "stock/apply", invalid, fingerprint(invalid, "stock")
        ).json()
        assert refused["errors"] == bad["errors"]
        below = encode([{**selected[0], "on_hand": "1"}])
        assert post_file(admin, "stock/preview", below).json()["errors"] == [
            {"row": 2, "code": "stock_below_held"}
        ]
        duplicate = encode([selected[0], selected[0]])
        assert post_file(admin, "stock/preview", duplicate).json()["errors"] == [
            {"row": 3, "code": "duplicate_row"}
        ]
        assert (
            post_file(admin, "stock/preview", b"x" * (limit_bytes + 1)).status_code
            == 413
        )
        assert post_file(admin, "stock/preview", b"sku,on_hand,count\r\n").json()[
            "errors"
        ] == [
            {
                "row": 1,
                "code": "invalid_columns",
                "expected": ["store", "sku", "lot", "on_hand", "revision"],
                "missing": ["store", "lot", "revision"],
            }
        ]
        assert post_file(admin, "weights/preview", b"\xff").json()["errors"] == [
            {"row": 1, "code": "invalid_csv"}
        ]
        preview = post_file(admin, "stock/preview", valid).json()
        assert (
            preview["changes"][0]["before"] == "3"
            and preview["changes"][0]["after"] == "6"
        )
        with Session(database_engine()) as db:
            stock = db.get(Inventory, (first, variant_id, "=lot"))
            assert stock is not None and stock.on_hand == 3
        assert (
            post_file(
                admin, "stock/apply", valid + b"\r\n", preview["fingerprint"]
            ).status_code
            == 409
        )
        # Previews and refused files leave no trace; one change is one line.
        assert audited(mark) == []
        assert not post_file(
            admin, "stock/apply", valid, preview["fingerprint"]
        ).json()["errors"]
        stale = post_file(admin, "stock/apply", valid, preview["fingerprint"]).json()
        assert stale["errors"] == [{"row": 2, "code": "row_changed"}]
        assert audited(mark) == [
            ("csv.import", file_subject("stock", valid), None),
            ("stock.adjust", str(variant_id), first),
        ]
        mark = audit_mark()
        with Session(database_engine()) as db:
            stock = db.get(Inventory, (first, variant_id, "=lot"))
            assert stock is not None and (
                stock.on_hand,
                stock.held,
                stock.revision,
            ) == (6, 2, 2)
            movement = db.get(DeskStockMovement, (first, variant_id, "=lot", 2))
            assert movement is not None and movement.delta == 3

        exported = admin.get(f"{export}/products", params={"store_id": second})
        product = next(row for row in rows(exported.content) if row["sku"] == sku)
        # Delivery cannot be quoted without a weight, so an empty cell never clears one.
        blank = encode([{**product, "weight_grams": ""}])
        assert post_file(admin, "weights/preview", blank).json()["errors"] == [
            {"row": 2, "code": "weight_required"}
        ]
        with Session(database_engine()) as db, db.begin():
            variant = db.get(Variant, variant_id)
            assert variant is not None
            variant.weight_grams = None
        clean = post_file(admin, "weights/preview", blank).json()
        assert not clean["errors"] and not clean["changes"]
        with Session(database_engine()) as db, db.begin():
            variant = db.get(Variant, variant_id)
            assert variant is not None
            variant.weight_grams = 5000
        weights = encode([{**product, "weight_grams": "6250"}])
        preview = post_file(admin, "weights/preview", weights).json()
        assert preview["changes"][0]["before"] == "5000"
        with Session(database_engine()) as db, db.begin():
            variant = db.get(Variant, variant_id)
            assert variant is not None and variant.weight_grams == 5000
        assert not post_file(
            admin, "weights/apply", weights, preview["fingerprint"]
        ).json()["errors"]
        with Session(database_engine()) as db:
            variant = db.get(Variant, variant_id)
            assert variant is not None and (
                variant.weight_grams,
                variant.price_vnd,
                variant.revision,
            ) == (6250, 6_500_125, 2)
            product_id = variant.product_id
        assert audited(mark) == [
            ("csv.import", file_subject("weights", weights), None),
            ("product.edit", str(product_id), None),
        ]
        listed = admin.get("/api/admin/audit", params={"action": "csv.import"})
        assert listed.json()["entries"][0]["subject_id"] == file_subject(
            "weights", weights
        )


def test_csv_weight_edit_removes_only_that_skus_weight_source(
    checkout_data: tuple[TestClient, str, list[int]],
) -> None:
    _, sku, _ = checkout_data
    source: dict[str, JsonValue] = {
        "status": "model_figure",
        "source_grams": 5000,
        "quoted_figure": "5 kg",
    }
    with Session(database_engine()) as db, db.begin():
        product = db.scalar(select(Product).where(Product.slug == sku))
        assert product is not None
        product.provenance = {
            "maker": "Example",
            "variant_weight_sources": {sku: source, "other-size": source},
        }
    with TestClient(app, base_url=origin) as admin:
        staff_login(admin, None)
        weights = encode([{"sku": sku, "revision": "1", "weight_grams": "6250"}])
        preview = post_file(admin, "weights/preview", weights).json()
        assert not preview["errors"]
        assert not post_file(
            admin, "weights/apply", weights, preview["fingerprint"]
        ).json()["errors"]
    with Session(database_engine()) as db:
        product = db.scalar(select(Product).where(Product.slug == sku))
        assert product is not None and product.provenance == {
            "maker": "Example",
            "variant_weight_sources": {"other-size": source},
        }


def test_csv_exports_are_store_scoped_and_orders_have_no_contact_details(
    checkout_data: tuple[TestClient, str, list[int]],
) -> None:
    buyer, sku, stores = checkout_data
    first, second = stores
    day = date(2099, 1, 4)
    start = datetime.combine(day, datetime.min.time(), local_time) + timedelta(hours=9)
    with Session(database_engine()) as db, db.begin():
        codes = dict(db.execute(select(Store.id, Store.code)).tuples().all())
        variant = db.scalar(select(Variant).where(Variant.sku == sku))
        assert variant is not None
        first_stock = db.get(Inventory, (first, variant.id, "unverified"))
        assert first_stock is not None
        db.delete(first_stock)
        slot = PickupSlot(
            store_id=second,
            starts_at=start,
            ends_at=start + timedelta(hours=1),
            capacity=1,
        )
        db.add_all(
            [
                slot,
                PickupSlot(
                    store_id=first,
                    starts_at=start,
                    ends_at=start + timedelta(hours=1),
                    capacity=0,
                    closed=True,
                ),
            ]
        )
        db.add_all(
            [
                WorkshopDay(store_id=first, day=day, intervals=[]),
                WorkshopDay(store_id=second, day=day, intervals=[[480, 600]]),
            ]
        )
        db.flush()
        slot_id = slot.id
    order = pay_request(buyer, sku, 1, pickup_store_id=second, pickup_slot_id=slot_id)
    placed = buyer.post(
        "/api/orders", headers={**headers, "Idempotency-Key": "csv"}, json=order
    )
    assert placed.status_code == 201, placed.text
    order_id = str(UUID(placed.json()["order_id"]))
    with (
        TestClient(app, base_url=origin, client=(sku, 5001)) as staff,
        TestClient(app, base_url=origin, client=(sku, 5002)) as admin,
    ):
        assert staff.get(f"{export}/orders").status_code == 401
        staff_login(staff, first)
        staff_login(admin, None)
        assert all(
            row["store"] == codes[first]
            for row in rows(staff.get(f"{export}/stock").content)
        )
        assert all(
            row["sku"] != sku for row in rows(staff.get(f"{export}/products").content)
        )
        assert order_id not in staff.get(f"{export}/orders").text
        a = admin.get(f"{export}/orders")
        exported = next(row for row in rows(a.content) if row["order_id"] == order_id)
        assert exported.pop("placed_at")
        assert exported == {
            "order_id": order_id,
            "state": "pending",
            "fulfilment": "pickup",
            "currency": "VND",
            "total_minor": "6500125",
        }
        with Session(database_engine()) as db, db.begin():
            saved = db.get(Order, UUID(order_id))
            assert saved is not None
            # Half past midnight in the shop is still the day before in UTC.
            saved.snapshot = {
                **saved.snapshot,
                "reserved_at": "2098-05-04T17:30:00+00:00",
            }
        for period, found in (
            ({"start": "2098-05-05", "end": "2098-05-05"}, True),
            ({"start": "2098-05-05"}, True),
            ({"start": "2098-05-04", "end": "2098-05-04"}, False),
            ({"start": "2098-05-06"}, False),
        ):
            assert (
                order_id in admin.get(f"{export}/orders", params=period).text
            ) is found
        for kind in ("products", "stock"):
            refused = admin.get(f"{export}/{kind}", params={"start": "2098-05-05"})
            assert refused.status_code == 422
        # Order values are revenue, which staff cannot see.
        assert staff.get(f"{export}/orders").text.lstrip("\ufeff").splitlines()[0] == (
            "order_id,state,placed_at,fulfilment"
        )
        assert "buyer@example.test" not in a.text and "000123" not in a.text
        assert "address" not in a.text.splitlines()[0]
        assert (
            staff.get(f"{export}/stock", params={"store_id": second}).status_code == 404
        )
        for kind in ("workshop-days", "pickup-slots"):
            result = staff.get(
                f"{export}/{kind}",
                params={"start": day.isoformat(), "end": day.isoformat()},
            )
            filtered = rows(result.content)
            assert len(filtered) == 1 and filtered[0]["store"] == codes[first]
            assert not rows(
                staff.get(
                    f"{export}/{kind}",
                    params={"start": "2099-01-03", "end": "2099-01-03"},
                ).content
            )
        assert post_file(staff, "stock/preview", b"x").status_code == 403
        assert post_file(staff, "stock/apply", b"x", "a" * 64).status_code == 403


@pytest.mark.parametrize(
    "cell",
    ["=1+1", "+1", "-1", "@SUM(A1)", " =1", "\t=1", "\r=1", "\n=1", "＝1", "'=1"],
)
def test_exported_text_never_starts_a_spreadsheet_formula(cell: str) -> None:
    exported = str(safe_cell(cell))
    assert exported == "'" + cell
    assert literal(exported) == cell
    assert safe_cell("plain-sku") == literal("plain-sku") == "plain-sku"


def test_import_needs_our_origin_an_administrator_and_a_bounded_file(
    checkout_data: tuple[TestClient, str, list[int]],
) -> None:
    visitor, sku, _ = checkout_data
    body = b"sku,weight_grams,revision\r\n" + f"{sku},6000,1\r\n".encode()
    with TestClient(app, base_url=origin, client=(uuid4().hex, 5000)) as admin:
        staff_login(admin, None)
        token = post_file(admin, "weights/preview", body).json()["fingerprint"]
        assert post_file(visitor, "weights/preview", body).status_code == 403
        assert post_file(visitor, "weights/apply", body, token).status_code == 403
        for path in ("weights/preview", "weights/apply"):
            foreign = admin.post(
                f"{write}/{path}",
                content=body,
                headers={
                    "Content-Type": "text/csv",
                    "Origin": "https://elsewhere.test",
                    "X-Tori-Preview": token,
                },
            )
            assert foreign.status_code == 403
        many = b"sku,weight_grams,revision\r\n" + b"x,1,1\r\n" * (limit_rows + 1)
        assert post_file(admin, "weights/preview", many).json()["errors"] == [
            {"row": limit_rows + 2, "code": "too_many_rows"}
        ]


def test_two_imports_of_one_file_change_the_stock_once(
    checkout_data: tuple[TestClient, str, list[int]],
) -> None:
    _, sku, stores = checkout_data
    with Session(database_engine()) as db:
        codes = dict(db.execute(select(Store.id, Store.code)).tuples().all())
        variant_id = db.scalar(select(Variant.id).where(Variant.sku == sku))
    body = encode(
        [
            {
                "store": codes[store],
                "sku": sku,
                "lot": "unverified",
                "on_hand": "7",
                "revision": "1",
            }
            for store in stores
        ]
    )
    with TestClient(app, base_url=origin, client=(uuid4().hex, 5000)) as admin:
        staff_login(admin, None)
        token = post_file(admin, "stock/preview", body).json()["fingerprint"]
        both = Barrier(2)

        def apply(_: int) -> int:
            both.wait(timeout=10)
            return len(post_file(admin, "stock/apply", body, token).json()["errors"])

        with ThreadPoolExecutor(max_workers=2) as pool:
            assert sorted(pool.map(apply, range(2))) == [0, 2]
    with Session(database_engine()) as db:
        moves = db.scalars(
            select(DeskStockMovement.delta).where(
                DeskStockMovement.variant_id == variant_id
            )
        ).all()
        assert moves == [6, 6]


def test_an_export_keeps_every_row_in_few_pieces() -> None:
    async def pieces() -> list[str]:
        answer = csv_response("stock", ("n", "name"), ((n, "=x") for n in range(2500)))
        return [str(piece) async for piece in answer.body_iterator]

    sent = asyncio.run(pieces())
    # The header, then up to a thousand rows at a time.
    assert len(sent) == 4
    rows = list(csv.reader(io.StringIO("".join(sent).removeprefix("\ufeff"))))
    assert rows == [["n", "name"], *([str(n), "'=x"] for n in range(2500))]
