import json
import os
from pathlib import Path
from urllib.parse import urlsplit
from uuid import uuid4

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from tori.catalogue import catalogue_poster
from tori.db import database_engine
from tori.demo import catalogue_path
from tori.fetch_catalogue_photos import (
    AllowedRedirects,
    check_source,
    image_format,
    public,
)
from tori.models import Product
from tori.real_catalogue import seed_real_catalogue

# No official photo of these two was found. The shop says so instead of guessing.
without_photo = {"giant-illuminator-light-combo", "giant-race-day-short-sleeve-jersey"}


def test_every_catalogue_photo_is_a_file_of_ours() -> None:
    used: set[Path] = set()
    for record in json.loads(catalogue_path.read_bytes()):
        slug, photos = record["id"], record["photos"]
        assert bool(photos) != (slug in without_photo), slug
        assert photos or "photos" in record["missing"], slug
        for photo in photos:
            url, source = photo["url"], urlsplit(photo["source_url"])
            assert url.startswith(f"/photos/{slug}/") and ".." not in url, url
            assert source.scheme == "https" and source.netloc, slug
            path = public / url[1:]
            assert path.is_file(), url
            assert image_format(path.read_bytes()) == "webp", url
            # The product page shows the small copy in its row of photos.
            small = path.with_name(f"{path.stem}-160.webp")
            assert small.is_file(), url
            assert small.stat().st_size < 12 * 1024, url
            middle = path.with_name(f"{path.stem}-720.webp")
            assert middle.is_file(), url
            used |= {path, small, middle}
    stored = {path for path in (public / "photos").rglob("*") if path.is_file()}
    assert stored == used
    assert sum(path.stat().st_size for path in stored) < 16 * 1024 * 1024


@pytest.mark.parametrize(
    "url",
    [
        "http://www.topeak.com/a.png",
        "https://giant.vn/a.jpg",
        "https://www.topeak.com.example.test/a.png",
        "https://user@www.topeak.com/a.png",
        "file:///etc/passwd",
    ],
)
def test_photo_fetch_refuses_other_sources(url: str) -> None:
    with pytest.raises(ValueError):
        check_source(url)
    with pytest.raises(ValueError):
        AllowedRedirects().redirect_request(None, None, 302, "", None, url)  # type: ignore[arg-type]


def test_photo_fetch_refuses_what_is_not_an_image() -> None:
    with pytest.raises(ValueError):
        image_format(b"<!doctype html>")


@pytest.mark.skipif(
    "TORI_TEST_DATABASE_URL" not in os.environ,
    reason="Set TORI_TEST_DATABASE_URL to a migrated disposable PostgreSQL database",
)
def test_import_moves_an_earlier_shop_to_our_photos(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setenv("DATABASE_URL", os.environ["TORI_TEST_DATABASE_URL"])
    slug = f"{uuid4().hex}-cage-clamp"
    records = json.loads(catalogue_path.read_bytes())
    record = next(
        row for row in records if row["id"].endswith("water-bottle-cage-clamp")
    )
    new = {**record, "id": slug}
    old = {**new, "photos": [{"url": photo["source_url"]} for photo in new["photos"]]}
    snapshot = tmp_path / "catalogue.json"
    with Session(database_engine()) as db, db.begin():
        snapshot.write_text(json.dumps([old]))
        assert seed_real_catalogue(db, snapshot) == 1
        product = db.scalar(select(Product).where(Product.slug == slug))
        assert product is not None
        assert catalogue_poster(product) is None
        snapshot.write_text(json.dumps([new]))
        assert seed_real_catalogue(db, snapshot) == 0
        assert product.provenance["photos"] == new["photos"]
        assert catalogue_poster(product) == new["photos"][0]["url"]
        product.lifecycle = "archived"
