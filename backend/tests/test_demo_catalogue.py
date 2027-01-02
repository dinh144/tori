import csv
import json
import re
from pathlib import Path
from uuid import UUID

import demo_helpers
import pytest
from demo_helpers import backend, run, secrets
from fastapi.testclient import TestClient
from sqlalchemy import select, text
from sqlalchemy.orm import Session
from test_checkout import headers, origin, pay_request

from tori.db import database_engine
from tori.demo import (
    accounts,
    catalogue_path,
    provinces_path,
    weight_bands,
    weights_path,
)
from tori.main import app
from tori.models import (
    Product,
    Variant,
)
from tori.orders import decide_capture
from tori.real_catalogue import (
    VariantWeightSource,
    read_variant_weights,
    seed_real_catalogue,
)

# A module name, so pytest finds the fixture.
empty_database = demo_helpers.empty_database


def counts() -> dict[str, int]:
    tables = (
        "products",
        "inventory",
        "delivery_localities",
        "delivery_coverage",
        "shipping_weight_bands",
        "pickup_slots",
        "workshop_days",
        "users",
        "knowledge_answers",
    )
    with database_engine().connect() as db:
        return {
            table: db.scalar(text(f"SELECT count(*) FROM {table}")) or 0
            for table in tables
        }


def buy(sku: str, **destination: int | str | list[str]) -> dict[str, object]:
    with TestClient(app, base_url=origin) as client:
        body = pay_request(client, sku, 1, **destination)
        placed = client.post(
            "/api/orders", headers={**headers, "Idempotency-Key": sku}, json=body
        )
        assert placed.status_code == 201, placed.text
        order_id = placed.json()["order_id"]
        total = client.get(f"/api/orders/{order_id}").json()["total_minor"]
        with Session(database_engine()) as db, db.begin():
            decide_capture(db, UUID(order_id), f"intent-{sku}", total, "VND")
        order: dict[str, object] = client.get(f"/api/orders/{order_id}").json()
        assert order["state"] == "kept"
        return order


def test_one_command_makes_an_empty_database_sellable(
    empty_database: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    status, output = run("alembic", "upgrade", "head")
    assert status == 0, output

    # The CLI opens a separate connection. Freeze its clock and the API's clock
    # in this disposable database, then move both across midnight in Vietnam.
    def set_clock(utc: str) -> None:
        with database_engine().begin() as db:
            db.execute(
                text(
                    "CREATE OR REPLACE FUNCTION public.clock_timestamp() "
                    f"RETURNS timestamptz LANGUAGE SQL STABLE RETURN TIMESTAMPTZ '{utc}'"
                )
            )

    monkeypatch.setenv("PGOPTIONS", "-c search_path=public,pg_catalog")
    set_clock("2027-01-02 16:59:59+00")

    status, output = run("tori.demo", TORI_DEMO_ADMIN_PASSWORD="too-short")
    assert status == 1 and "TORI_DEMO_ADMIN_PASSWORD" in output
    assert counts()["products"] == counts()["users"] == 0

    status, output = run("tori.demo")
    assert status == 0, output
    assert counts()["users"] == 0
    status, output = run("tori.demo", **secrets)
    assert status == 0, output
    seeded = counts()
    assert seeded == {
        **seeded,
        "products": 84,
        "delivery_localities": 34,
        "delivery_coverage": 68,
        "shipping_weight_bands": 102,
        "pickup_slots": 168,
        "workshop_days": 56,
        "users": 4,
    }
    with database_engine().connect() as db:
        codes = db.scalars(
            text("SELECT code FROM product_categories WHERE code IN (name_vi, name_en)")
        ).all()
    assert codes == [], "a category shows its code as its name"

    with TestClient(app, base_url=origin) as client:
        for email, role, _, variable in accounts:
            signed_in = client.post(
                "/api/auth/login",
                headers=headers,
                json={"email": email, "password": secrets[variable]},
            )
            assert signed_in.json() == {"email": email, "role": role}
    with TestClient(app, base_url=origin) as client:
        store = next(
            row["id"]
            for row in client.get("/api/stores").json()
            if row["code"] == "hcmc"
        )
        slots = client.get("/api/pickup-slots", params={"store_id": store}).json()
        # A bike needs 24 hours of preparation.
        slot = slots[6]["id"]

    bike = buy("TORI-GIANT-ESCAPE-DISC-2-3", pickup_store_id=store, pickup_slot_id=slot)
    assert bike["appointment"] and not bike["shipments"]
    accessory = buy(
        "TORI-CAMELBAK-PODIUM-620-1",
        delivery_locality="can-tho",
        delivery_address="1 Demo Street, Phường Ninh Kiều",
    )
    assert accessory["fee_minor"] == 35_000 and accessory["shipments"]

    before = counts()
    status, output = run("tori.demo", **secrets)
    assert status == 1 and "--allow-orders" in output
    status, output = run("tori.demo", "--allow-orders", **secrets)
    assert status == 0, output
    assert counts() == before == seeded

    set_clock("2027-01-02 17:00:00+00")
    status, output = run("tori.demo", "--allow-orders", **secrets)
    assert status == 0, output
    assert counts() == {**seeded, "pickup_slots": 174, "workshop_days": 58}


def test_a_shop_seeded_from_an_older_snapshot_gets_the_new_products(
    empty_database: None, tmp_path: Path
) -> None:
    assert run("alembic", "upgrade", "head")[0] == 0
    records = json.loads(catalogue_path.read_bytes())
    tyre = "maxxis-pursuer-700x28c"
    # The older snapshot gave the tyre a bike's spec table and lacked half the items.
    old = [
        {**record, "specs": {"Lốp xe/Tires": "Giant S-R4, 700×25"}}
        if record["id"] == tyre
        else record
        for index, record in enumerate(records)
        if index % 2 or record["id"] == tyre
    ]
    prefixes = {f"TORI-{record['id'].upper()}-" for record in old}
    with weights_path.open(newline="") as source:
        rows = list(csv.DictReader(source))
    old_weights = tmp_path / "weights.csv"
    with old_weights.open("w", newline="") as target:
        writer = csv.DictWriter(target, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(
            row for row in rows if row["sku"][: row["sku"].rindex("-") + 1] in prefixes
        )
    old_snapshot = tmp_path / "catalogue.json"
    old_snapshot.write_text(json.dumps(old))
    with Session(database_engine()) as db, db.begin():
        assert seed_real_catalogue(db, old_snapshot, old_weights) == len(old)

    status, output = run("tori.demo")
    assert status == 0, output
    assert counts()["products"] == len(records)
    with Session(database_engine()) as db:
        product = db.scalar(select(Product).where(Product.slug == tyre))
        assert product is not None
        assert product.specs == {} and product.provenance["specs"] is None


def test_no_option_of_the_catalogue_is_cut_short() -> None:
    sizes: dict[str, list[str]] = {}
    for record in json.loads(catalogue_path.read_bytes()):
        named = record["sizes"] if isinstance(record["sizes"], list) else []
        sizes[f"TORI-{record['id'].upper()}"] = named
        for option in [*named, *(record["colors"] or [])]:
            assert option == option.strip(" -/,;") != "", (record["id"], option)
            assert option.count("(") == option.count(")"), (record["id"], option)
    with weights_path.open(newline="") as source:
        for row in csv.DictReader(source):
            if row["status"] in ("exact", "model_figure"):
                known = sizes[row["sku"].rsplit("-", 1)[0]] or [""]
                assert row["variant_size"] in known, row["sku"]


def test_a_seeded_shop_gets_the_whole_name_of_a_cut_size(
    empty_database: None, tmp_path: Path
) -> None:
    assert run("alembic", "upgrade", "head")[0] == 0
    whole, helmet = "UY (50 - 57cm)", "TORI-BELL-SIDETRACK-2-"
    cut = tmp_path / "catalogue.json"
    cut.write_text(catalogue_path.read_text().replace(whole, "UY (50"))
    cut_weights = tmp_path / "weights.csv"
    cut_weights.write_text(weights_path.read_text().replace(whole, "UY (50"))
    with Session(database_engine()) as db, db.begin():
        seed_real_catalogue(db, cut, cut_weights)

    def options() -> dict[str, tuple[int, dict[str, str]]]:
        with Session(database_engine()) as db:
            return {
                sku: (key, value)
                for sku, key, value in db.execute(
                    select(Variant.sku, Variant.id, Variant.options)
                )
            }

    before = options()
    assert before[f"{helmet}1"][1] == {"size": "UY (50", "finish": "Black"}
    expected = {
        sku: (key, {**value, "size": whole} if sku.startswith(helmet) else value)
        for sku, (key, value) in before.items()
    }
    for _ in range(2):
        status, output = run("tori.demo")
        assert status == 0, output
        assert options() == expected


def test_every_weighed_bike_fits_the_seeded_delivery_bands() -> None:
    weights = read_variant_weights(weights_path)
    slugs = {
        f"TORI-{row['id'].upper()}-"
        for row in json.loads(catalogue_path.read_text())
        if row["department"] == "bikes"
    }
    bikes = {
        sku: source
        for sku, source in weights.items()
        if sku[: sku.rindex("-") + 1] in slugs
    }
    assert len(bikes) == 138
    assert max(source.source_grams for source in bikes.values()) == 24_303
    assert weight_bands[-1][0] >= 24_303


def test_a_chain_sold_longer_than_the_weighed_one_has_no_weight() -> None:
    # SRAM gives 240 g for 114 links; the shop sells 126.
    chain = "TORI-SRAM-XX-SL-EAGLE-TRANSMISSION-CHAIN-1"
    assert chain not in read_variant_weights(weights_path)


def test_only_a_plain_maker_figure_counts_for_the_whole_model(tmp_path: Path) -> None:
    row = {
        "sku": "BIKE-1",
        "status": "model_figure",
        "variant_size": "S",
        "finish": "",
        "source_grams": "13600",
        "applicable_size": "M",
        "url": "https://www.example.com/bike",
        "access_date": "2026-12-22",
        "quoted_figure": "13.6 kg (M)",
        "source_level": "maker",
        "weight_basis": "bare",
    }
    path = tmp_path / "weights.csv"

    def read(**changes: str) -> dict[str, VariantWeightSource]:
        with path.open("w", newline="") as target:
            writer = csv.DictWriter(target, fieldnames=list(row))
            writer.writeheader()
            writer.writerow({**row, **changes})
        return read_variant_weights(path)

    assert read()["BIKE-1"].status == "model_figure"
    assert read(status="other_size") == {}
    changes: dict[str, str]
    for changes in (
        {"quoted_figure": "From 13.6 kg"},
        {"quoted_figure": "ab 13,6 kg"},
        {"source_level": "dealer"},
        {"status": "exact"},
    ):
        with pytest.raises(ValueError, match="BIKE-1"):
            read(**changes)


def test_checkout_provinces_match_the_delivery_areas() -> None:
    fields = ("code", "name_vi", "name_en", "wards")
    areas = json.loads(provinces_path.read_text())
    picker = json.loads(
        (backend.parent / "frontend" / "src" / "provinces.json").read_text()
    )
    assert len(areas) == 34
    assert [[row[field] for field in fields] for row in picker] == [
        [row[field] for field in fields] for row in areas
    ]
    assert sum(len(row["wards"]) for row in picker) == 3321


def test_the_assistant_answers_can_be_loaded_alone(empty_database: None) -> None:
    assert run("alembic", "upgrade", "head")[0] == 0
    code, output = run("tori.demo", "--answers-only")
    assert code == 0 and "Loaded 62 answers for the assistant." in output, output
    assert counts()["products"] == 0 and counts()["knowledge_answers"] == 62
    code, output = run("tori.demo")
    assert code == 0 and "Loaded 0 answers for the assistant." in output, output
    with database_engine().connect() as db:
        sources = db.scalar(text("SELECT count(DISTINCT source) FROM knowledge_texts"))
    assert sources == 62 + 4  # With the journal, once it is there.


def test_journal_is_added_once_and_keeps_edits(empty_database: None) -> None:
    assert run("alembic", "upgrade", "head")[0] == 0
    code, output = run("tori.demo")
    assert code == 0 and "Added 4 journal articles." in output, output
    with database_engine().begin() as db:
        db.execute(
            text(
                "UPDATE journal_posts SET title_vi = 'Edited' WHERE slug = 'chon-co-xe'"
            )
        )
        covers = db.scalar(text("SELECT count(cover_url) FROM journal_posts"))
    assert covers == 4
    code, output = run("tori.demo", "--journal-only")
    assert code == 0 and "Added 0 journal articles." in output, output
    with TestClient(app, base_url=origin) as client:
        for locale in ("vi", "en"):
            listed = client.get(f"/api/journal?locale={locale}").json()
            assert len(listed) == 4
            for post in listed:
                article = client.get(f"/api/journal/{post['slug']}?locale={locale}")
                assert article.json()["body"]
                words = len(re.sub(r"\]\([^)]*\)", "]", article.json()["body"]).split())
                assert 400 <= words <= 700, (post["slug"], locale, words)
        edited = client.get("/api/journal/chon-co-xe?locale=vi").json()
        assert edited["title"] == "Edited"
