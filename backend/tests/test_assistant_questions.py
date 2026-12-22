import os

import pytest
from assistant_eval import Scratch
from pydantic import JsonValue
from sqlalchemy import select
from sqlalchemy.orm import Session

from tori.assistant_questions import answerable, suggested_questions
from tori.db import database_engine
from tori.models import Product


def product(**changes: JsonValue) -> dict[str, JsonValue]:
    variant: JsonValue = {"options": {}, "weight_grams": None}
    return {"from_price_vnd": None, "variants": [variant], "specs": {}} | changes


def test_missing_facts_are_never_suggested() -> None:
    assert answerable(product(), "en") == [
        "Which store has this in stock?",
        "How many are left?",
    ]
    blank: JsonValue = {"Brakes": "N/A", "Battery": None, "Frame": "Not included"}
    assert answerable(product(specs=blank), "en") == answerable(product(), "en")
    full = product(specs={"Phanh": "Shimano MT200"}, recorded_weight="12 kg")
    assert answerable(full, "vi") == [
        "Sản phẩm này nặng bao nhiêu?",
        "Xe này dùng phanh gì?",
        "Cửa hàng nào còn hàng?",
    ]
    model = product(maker_weight_for_the_model_not_each_size="13,60 kg (maat M)")
    assert answerable(model, "en")[0] == "How much does this weigh?"


@pytest.mark.skipif(
    "TORI_TEST_DATABASE_URL" not in os.environ,
    reason="Set TORI_TEST_DATABASE_URL to a server where databases can be created",
)
def test_every_catalogue_product_has_three_questions(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    server = os.environ["TORI_TEST_DATABASE_URL"]
    monkeypatch.setenv("DATABASE_URL", server)
    with Scratch(server), Session(database_engine()) as db:
        slugs = list(db.scalars(select(Product.slug)))
        assert len(slugs) >= 60
        for slug in slugs:
            assert len(set(suggested_questions(slug, db, "vi"))) == 3, slug
        assert suggested_questions("no-such-product", db, "vi") == []
