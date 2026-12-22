import json
import re
from collections.abc import Iterator
from uuid import uuid4

import pytest
import test_checkout
from pydantic import JsonValue
from sqlalchemy import select
from sqlalchemy.orm import Session
from starlette.requests import Request
from starlette.responses import Response

from tori.assistant_tools import (
    TOOLS,
    Details,
    Search,
    ToolResult,
    closest,
    details,
    recorded_weight,
    run_tool,
    search,
)
from tori.db import database_engine
from tori.demo import catalogue_path
from tori.models import Product, ProductTranslation, Variant

pytestmark = test_checkout.pytestmark
checkout_data = test_checkout.checkout_data


@pytest.fixture
def catalogue() -> Iterator[tuple[Session, str]]:
    with Session(database_engine()) as db, db.begin():
        marker = uuid4().hex
        for kind in ("accessory", "helmet", "part", "tool", "wear", "electronics"):
            slug = f"{kind}-{marker}"
            product = Product(slug=slug, kind=kind, category="kids", lifecycle="active")
            db.add(product)
            db.flush()
            db.add(
                ProductTranslation(
                    product_id=product.id,
                    locale="vi",
                    name=f"Mũ {marker}",
                    description="Bảo vệ",
                )
            )
            db.add(
                Variant(
                    product_id=product.id,
                    sku=slug,
                    options={"size": "M"},
                    price_vnd=100_000 if kind != "helmet" else None,
                )
            )
        db.flush()
        yield db, marker
        db.rollback()


@pytest.mark.usefixtures("checkout_data")
def test_department_and_variant_filters(catalogue: tuple[Session, str]) -> None:
    db, marker = catalogue
    cards = search(db, Search(category="kids", keywords=f"mu {marker}", size="m"), "vi")
    assert {card.kind for card in cards} == {
        "accessory",
        "helmet",
        "part",
        "tool",
        "wear",
        "electronics",
    }
    assert cards[-1].kind == "helmet" and cards[-1].from_price_vnd is None
    assert (
        search(db, Search(kind="helmet", keywords=marker, max_price_vnd=100_000), "vi")
        == []
    )
    assert search(db, Search(kind="part", keywords=marker, in_stock=True), "vi") == []
    (part,) = search(
        db, Search(kind="part", keywords=marker, max_price_vnd=100_000), "vi"
    )
    assert part.from_price_vnd == 100_000 and part.available == 0


@pytest.mark.usefixtures("checkout_data")
def test_details_ignore_archived_variants_and_carry_server_prices(
    catalogue: tuple[Session, str],
) -> None:
    db, marker = catalogue
    part = f"part-{marker}"
    variant = db.scalar(select(Variant).where(Variant.sku == part))
    assert variant is not None
    resolved = details(db, Details(product_ids=[part, f"wear-{marker}"]), "vi")
    assert [card.from_price_vnd for card in resolved.cards] == [100_000, 100_000]
    assert resolved.comparison
    variant.archived = True
    db.flush()
    assert details(db, Details(product_ids=[part]), "vi").cards == []


@pytest.mark.usefixtures("checkout_data")
def test_recorded_weight_and_missing_part_number_are_told(
    catalogue: tuple[Session, str],
) -> None:
    db, marker = catalogue
    slug = f"part-{marker}"
    product = db.scalar(select(Product).where(Product.slug == slug))
    assert product is not None
    product.provenance = {"weight": {"kg": 11.3, "qualifier": "from"}}
    db.flush()
    (facts,) = json.loads(
        json.dumps(details(db, Details(product_ids=[slug]), "vi").facts)
    )
    assert facts["recorded_weight"] == "from 11.3 kg"

    request = Request({"type": "http", "headers": []})
    arguments = {
        "host_sku": "unknown",
        "attachment_sku": slug,
        "interface": "valve",
    }
    answer = run_tool(
        db, request, Response(), None, "vi", "check_part_fit", arguments
    ).facts
    assert isinstance(answer, dict) and answer["result"] == "unknown"
    assert "part number" in str(answer["needed"])
    del arguments["host_sku"]
    answer = run_tool(
        db, request, Response(), None, "vi", "check_part_fit", arguments
    ).facts
    assert "part number" in str(answer)


@pytest.mark.usefixtures("checkout_data")
def test_a_model_weight_is_never_told_as_the_weight_of_a_size(
    catalogue: tuple[Session, str],
) -> None:
    db, marker = catalogue
    slug = f"part-{marker}"
    product = db.scalar(select(Product).where(Product.slug == slug))
    variant = db.scalar(select(Variant).where(Variant.sku == slug))
    assert product is not None and variant is not None
    source: dict[str, JsonValue] = {
        "source_grams": 13_600,
        "quoted_figure": "13,60 kg (maat M)",
    }
    key = "maker_weight_for_the_model_not_each_size"
    for status, grams, exact, model in (
        ("model_figure", 13_600, None, "13,60 kg (maat M)"),
        ("exact", 13_600, 13_600, None),
        # Staff weighed the bike after the import.
        ("model_figure", 14_000, 14_000, None),
    ):
        product.provenance = {
            "variant_weight_sources": {slug: {**source, "status": status}}
        }
        variant.weight_grams = grams
        db.flush()
        (facts,) = json.loads(
            json.dumps(details(db, Details(product_ids=[slug]), "vi").facts)
        )
        (told,) = facts["variants"]
        assert told["weight_grams"] == exact and facts.get(key) == model


def test_weights_without_a_unit_are_not_facts() -> None:
    told = {
        item["id"]: recorded_weight(item)
        for item in json.loads(catalogue_path.read_text())
        if item["department"] == "bikes" and item["weight"] is not None
    }
    # Canyon records bare pounds; 19.58 must never be told as kilograms.
    assert [slug for slug, weight in told.items() if weight is None] == [
        slug for slug in told if slug.startswith("canyon-")
    ]
    assert len([weight for weight in told.values() if weight]) == 13


def test_the_model_is_told_every_category_of_the_shop() -> None:
    told = TOOLS["search_products"][1]
    categories = {item["category"] for item in json.loads(catalogue_path.read_text())}
    for item in sorted(categories):
        assert re.search(rf"[ :]{re.escape(item)} ?[,;(.]", told), item


def test_misspelled_words_find_the_nearest_word_of_the_catalogue() -> None:
    known = {
        "trek",
        "marlin",
        "giant",
        "escape",
        "disc",
        "canyon",
        "brompton",
        "shimano",
        "maxxis",
        "fx",
        "2",
    }
    for typed, meant in {
        "trech malin": "trek marlin",
        "gian escap disc2": "giant escape disc 2",
        "canion": "canyon",
        "bromton": "brompton",
        "simano": "shimano",
        "maxis": "maxxis",
    }.items():
        assert closest(typed.split(), known) == meant.split()
    # A maker that the shop does not sell stays as it is, and a model number too.
    for other in [
        "pinarelo",
        "merida",
        "cannondale",
        "scott",
        "bianchi",
        "cervelo",
        "java",
        "fuji",
    ]:
        assert closest([other], known) == [other]
    assert closest(["fx3"], known) == ["fx", "3"]


@pytest.mark.usefixtures("checkout_data")
def test_one_hit_comes_with_its_full_record(catalogue: tuple[Session, str]) -> None:
    db, marker = catalogue
    request = Request({"type": "http", "headers": []})

    def look(**arguments: str) -> ToolResult:
        return run_tool(
            db, request, Response(), None, "vi", "search_products", arguments
        )

    one = look(kind="part", keywords=marker)
    (facts,) = json.loads(json.dumps(one.facts))
    assert facts["variants"][0]["sku"] == f"part-{marker}"
    assert "variants" not in str(one.brief) and not one.comparison
    many = look(keywords=marker)
    assert len(many.cards) == 6 and "variants" not in str(many.facts)
