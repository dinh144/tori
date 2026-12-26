"""Search that ignores case and Vietnamese accents: fold the typed text and the column."""

import unicodedata
from typing import Any

from sqlalchemy import func
from sqlalchemy.sql.elements import ColumnElement

_accents = "àáảãạăằắẳẵặâầấẩẫậèéẻẽẹêềếểễệìíỉĩịòóỏõọôồốổỗộơờớởỡợùúủũụưừứửữựỳýỷỹỵđ"
_unaccented = "a" * 17 + "e" * 11 + "i" * 5 + "o" * 17 + "u" * 11 + "y" * 5 + "d"
_table = str.maketrans(_accents, _unaccented)


# Both compose first (NFC): some keyboards and files write a letter and its marks apart.
def fold(text: str) -> str:
    return unicodedata.normalize("NFC", text).lower().translate(_table)


def folded(column: ColumnElement[Any]) -> ColumnElement[str]:
    return func.translate(func.lower(func.normalize(column)), _accents, _unaccented)
