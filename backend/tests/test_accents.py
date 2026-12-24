"""Typed text and stored text fold to the same letters, however they are written."""

import unicodedata

import pytest
import test_checkout
from sqlalchemy import literal, select
from sqlalchemy.orm import Session

from tori.accents import _accents, fold, folded
from tori.db import database_engine

pytestmark = test_checkout.pytestmark
checkout_data = test_checkout.checkout_data


@pytest.mark.usefixtures("checkout_data")
@pytest.mark.parametrize("form", ["NFC", "NFD"])
@pytest.mark.parametrize("letters", [_accents, _accents.upper()])
def test_every_letter_loses_case_and_accent(letters: str, form: str) -> None:
    written = unicodedata.normalize("NFD", letters.lower()).replace("đ", "d")
    plain = "".join(mark for mark in written if not unicodedata.combining(mark))
    typed = unicodedata.normalize("NFC" if form == "NFC" else "NFD", letters)
    assert fold(typed) == plain
    with Session(database_engine()) as db:
        assert db.scalar(select(folded(literal(typed)))) == plain
