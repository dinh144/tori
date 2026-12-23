import csv
import json
import os
import re
import subprocess
import sys
from collections.abc import Iterator
from pathlib import Path
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, make_url, text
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
from tori.orders import decide_capture
from tori.real_catalogue import VariantWeightSource, read_variant_weights

backend = Path(__file__).resolve().parents[1]
secrets = {variable: f"{variable.lower()}-{uuid4().hex}" for *_, variable in accounts}


@pytest.fixture
def empty_database(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    if "TORI_TEST_DATABASE_URL" not in os.environ:
        pytest.skip("Set TORI_TEST_DATABASE_URL to a disposable PostgreSQL server")
    url = make_url(os.environ["TORI_TEST_DATABASE_URL"])
    name = f"tori_demo_{uuid4().hex}"
    server = create_engine(url, isolation_level="AUTOCOMMIT")
    with server.connect() as connection:
        connection.execute(text(f"CREATE DATABASE {name}"))
    try:
        monkeypatch.setenv(
            "DATABASE_URL", url.set(database=name).render_as_string(hide_password=False)
        )
        monkeypatch.setenv("APP_ORIGIN", origin)
        monkeypatch.setenv("STRIPE_SECRET_KEY", "sk_test_fixture")
        monkeypatch.delenv("STRIPE_LOG", raising=False)
        for variable in secrets:
            monkeypatch.delenv(variable, raising=False)
        yield
        database_engine().dispose()
    finally:
        with server.connect() as connection:
            connection.execute(text(f"DROP DATABASE {name} WITH (FORCE)"))
        server.dispose()


def run(*command: str, **environment: str) -> tuple[int, str]:
    done = subprocess.run(
        [sys.executable, "-m", *command],
        cwd=backend,
        env={**os.environ, **environment},
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )
    output = done.stdout + done.stderr
    assert not any(secret in output for secret in environment.values())
    return done.returncode, output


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


def test_one_command_makes_an_empty_database_sellable(empty_database: None) -> None:
    status, output = run("alembic", "upgrade", "head")
    assert status == 0, output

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
        "products": 63,
        "delivery_localities": 34,
        "delivery_coverage": 68,
        "shipping_weight_bands": 102,
        "pickup_slots": 168,
        "workshop_days": 56,
        "users": 4,
    }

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
    fields = ("code", "name_vi", "name_en")
    areas = json.loads(provinces_path.read_text())
    picker = json.loads(
        (backend.parent / "frontend" / "src" / "provinces.json").read_text()
    )
    assert len(areas) == 34
    assert [[row[field] for field in fields] for row in picker] == [
        [row[field] for field in fields] for row in areas
    ]
    assert sum(len(row["wards"]) for row in picker) == 3321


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
