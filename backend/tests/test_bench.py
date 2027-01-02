import os

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from tori.db import database_engine
from tori.demo import seed_demo
from tori.handover import parts
from tori.main import app
from tori.models import Inventory, PartHotspot, Product, ProductMedia, Variant
from tori.rates import database_time
from tori.setups import Selection, pair_fit


@pytest.mark.skipif(
    "TORI_TEST_DATABASE_URL" not in os.environ,
    reason="Requires migrated disposable PostgreSQL",
)
def test_bench_places_catalogue_items_on_a_catalogue_bike(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("DATABASE_URL", os.environ["TORI_TEST_DATABASE_URL"])
    with Session(database_engine()) as db:
        seed_demo(db)
        db.commit()
    client = TestClient(app)

    response = client.get("/api/bench/trek-fx-2-gen-4")
    assert response.status_code == 200
    items = {item["slug"]: item for item in response.json()}
    rear_light = items["giant-recon-tl-100"]
    assert (rear_light["place"], rear_light["visible"]) == ("rear_light", True)
    assert rear_light["price_vnd"] and rear_light["fit"]["result"] == "unknown"
    rack = items["jett-alloy-rear-rack"]
    assert (rack["place"], rack["visible"]) == ("rack", True)
    assert rack["fit"]["result"] == "fits_by_specification"
    assert "rack & mudguard mounts" in rack["fit"]["host_spec"]
    assert rack["sku"] and rack["price_vnd"] and rack["name"]
    assert rack["finish"] == "Black"
    pads = items["jett-triple-compound-72mm-brake-pads"]
    assert (pads["place"], pads["visible"]) == ("brakes", False)
    assert pads["fit"]["result"] == "does_not_fit"
    assert items["thule-yepp-2-maxi-rack-mount"]["fit"]["result"] == "unknown"
    # Bikes and items with no place on the bench are not offered.
    assert "trek-fx-2-gen-4" not in items
    assert "shimano-pd-r550" not in items
    assert client.get("/api/bench/trek-fx-2-gen-4?locale=en").json()[0]["name"]

    assert client.get("/api/bench/jett-alloy-rear-rack").status_code == 404
    assert client.get("/api/bench/no-such-bike").status_code == 404

    with Session(database_engine()) as db, db.begin():
        stock = db.execute(
            select(Inventory, Variant.sku)
            .join(Variant, Variant.id == Inventory.variant_id)
            .join(Product, Product.id == Variant.product_id)
            .where(Product.slug == "jett-alloy-rear-rack")
        ).all()
        held = [((row.store_id, row.variant_id, row.lot), row.held) for row, _ in stock]
        for row, sku in stock:
            if sku == rack["sku"]:
                row.held = row.on_hand
    try:
        replacement = {
            item["slug"]: item
            for item in client.get("/api/bench/trek-fx-2-gen-4").json()
        }["jett-alloy-rear-rack"]
        assert replacement["sku"] and replacement["sku"] != rack["sku"]
        assert replacement["name"] == rack["name"]
        assert replacement["finish"] == "Silver"

        # Every variant sold out: the price still shows, but no SKU goes to the cart.
        with Session(database_engine()) as db, db.begin():
            for key, _ in held:
                row = db.get_one(Inventory, key)
                row.held = row.on_hand
        sold_out = {
            item["slug"]: item
            for item in client.get("/api/bench/trek-fx-2-gen-4").json()
        }["jett-alloy-rear-rack"]
        assert (sold_out["sku"], sold_out["price_vnd"]) == (None, rack["price_vnd"])
    finally:
        with Session(database_engine()) as db, db.begin():
            for key, value in held:
                db.get_one(Inventory, key).held = value


@pytest.mark.skipif(
    "TORI_TEST_DATABASE_URL" not in os.environ,
    reason="Requires migrated disposable PostgreSQL",
)
def test_setups_and_handover_fall_back_to_the_specifications(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("DATABASE_URL", os.environ["TORI_TEST_DATABASE_URL"])
    with Session(database_engine()) as db:
        seed_demo(db)
        db.commit()
        pairs = {
            product.slug: (variant, product)
            for variant, product in db.execute(
                select(Variant, Product)
                .join(Product, Product.id == Variant.product_id)
                .where(Product.slug.in_(["trek-fx-2-gen-4", "jett-alloy-rear-rack"]))
                .order_by(Variant.sku.desc())
            ).tuples()
        }
        host, bike = pairs["trek-fx-2-gen-4"]
        rack, _ = pairs["jett-alloy-rear-rack"]
        fit = pair_fit(
            db,
            Selection(
                sku=host.sku, mode="bike", variant_revision=1, product_revision=1
            ),
            Selection(
                sku=rack.sku,
                mode="installed",
                position="rack",
                variant_revision=1,
                product_revision=1,
            ),
            {variant.sku: (variant, product) for variant, product in pairs.values()},
        )
        assert fit is not None
        assert (fit.result, fit.evidence_id) == ("fits_by_specification", None)
        # The client names the interface; a rack is no brake cable.
        claimed = pair_fit(
            db,
            Selection(
                sku=host.sku, mode="bike", variant_revision=1, product_revision=1
            ),
            Selection(
                sku=rack.sku,
                mode="installed",
                position="rack",
                interface="brake_cable",
                variant_revision=1,
                product_revision=1,
            ),
            {variant.sku: (variant, product) for variant, product in pairs.values()},
        )
        assert claimed is not None and claimed.result == "unknown"

        media = ProductMedia(
            product_id=bike.id,
            version="one",
            poster_path="/fixture.webp",
            angle_paths=[],
            rights_record="fixture",
            photo_reviewed_at=database_time(db),
        )
        db.add(media)
        db.flush()
        db.add(
            PartHotspot(
                variant_id=host.id,
                revision=host.revision,
                media_id=media.id,
                reviewed_at=database_time(db),
                details={
                    "en": "Rack",
                    "vi": "Baga",
                    "interface": "rack_mount",
                    "services": [],
                    "skus": [rack.sku],
                },
            )
        )
        db.commit()
        client = TestClient(app)
        response = client.get(f"/api/products/{bike.slug}/parts?sku={host.sku}")
        assert response.status_code == 200, response.text
        option = response.json()[0]["options"][0]
        assert (option["sku"], option["result"]) == (
            rack.sku,
            "fits_by_specification",
        )
        assert "specification" not in option

        # A handover before inspection: no verdict, the specs only beside it.
        [point] = parts(db, host, host.revision, media.id, None, [], "vi")
        handover = point["options"][0]
        assert (
            handover["result"],
            handover["reason"],
            handover["specification"],
        ) == ("unknown", "inspection_required", "fits_by_specification")
