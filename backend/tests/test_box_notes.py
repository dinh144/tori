import json
import os
from pathlib import Path
from uuid import uuid4

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from tori.catalogue import MakerNote
from tori.db import database_engine
from tori.demo import catalogue_path
from tori.models import Product
from tori.real_catalogue import seed_real_catalogue

notes_filename = "box-notes-2026-12-29.json"
source_slug = "canyon-endurace-cf-6"


def test_box_notes_cover_only_sourced_catalogue_bikes() -> None:
    records = json.loads(catalogue_path.read_bytes())
    bikes = {row["id"] for row in records if row["department"] == "bikes"}
    notes = json.loads(catalogue_path.with_name(notes_filename).read_bytes())
    assert set(notes) == bikes - {"trek-precaliber-20-7-speed"}
    for pair in notes.values():
        assert set(pair) == {"box_contents", "assembly"}
        for value in pair.values():
            note = MakerNote.model_validate(value)
            assert note.vi and note.en and note.source_url.scheme == "https"
    assert (
        "does not say"
        in notes["brompton-electric-c-line-4-speed"]["box_contents"]["en"]
    )


def test_seed_refuses_unknown_box_notes_slug(tmp_path: Path) -> None:
    snapshot = tmp_path / catalogue_path.name
    snapshot.write_text("[]")
    notes = json.loads(catalogue_path.with_name(notes_filename).read_bytes())
    snapshot.with_name(notes_filename).write_text(
        json.dumps({"unknown-bike": notes[source_slug]})
    )
    with Session() as db, pytest.raises(ValueError, match="unknown-bike"):
        seed_real_catalogue(db, snapshot)


@pytest.mark.skipif(
    "TORI_TEST_DATABASE_URL" not in os.environ,
    reason="Set TORI_TEST_DATABASE_URL to a migrated disposable PostgreSQL database",
)
def test_seed_fills_missing_notes_without_overwriting_shop_edits(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setenv("DATABASE_URL", os.environ["TORI_TEST_DATABASE_URL"])
    records = json.loads(catalogue_path.read_bytes())
    record = next(row for row in records if row["id"] == source_slug)
    notes = json.loads(catalogue_path.with_name(notes_filename).read_bytes())[
        source_slug
    ]
    slug = f"{source_slug}-{uuid4().hex}"
    snapshot = tmp_path / catalogue_path.name
    snapshot.write_text(json.dumps([{**record, "id": slug}]))
    snapshot.with_name(notes_filename).write_text(json.dumps({slug: notes}))
    with Session(database_engine()) as db, db.begin():
        assert seed_real_catalogue(db, snapshot) == 1
        product = db.scalar(select(Product).where(Product.slug == slug))
        assert product is not None
        assert product.box_contents == notes["box_contents"]
        assert product.assembly == notes["assembly"]
        revision = product.revision
        assert seed_real_catalogue(db, snapshot) == 0
        db.refresh(product)
        assert product.revision == revision
        assert product.box_contents == notes["box_contents"]
        assert product.assembly == notes["assembly"]

        manual = {
            **notes["assembly"],
            "en": "Shop assembly note",
            "vi": "Ghi chú lắp ráp của cửa hàng",
        }
        product.assembly = manual
        product.box_contents = None
        assert seed_real_catalogue(db, snapshot) == 0
        db.refresh(product)
        assert product.box_contents == notes["box_contents"]
        assert product.assembly == manual
        assert product.revision == revision + 1
