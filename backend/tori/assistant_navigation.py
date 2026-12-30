import re
from collections.abc import Iterator
from typing import Annotated

from anthropic.types import ToolParam
from pydantic import Field, StrictBool, ValidationError
from sqlalchemy import text
from sqlalchemy.orm import Session

from tori.accents import fold
from tori.assistant import Input
from tori.assistant_shop import goods
from tori.assistant_tools import Slug
from tori.catalogue import Language
from tori.db import database_engine


class BikeFilters(Input):
    max_price_vnd: (
        Annotated[int, Field(strict=True, ge=100_000, le=200_000_000)] | None
    ) = None
    in_stock: StrictBool | None = None


class CompareBikes(Input):
    bikes: Annotated[list[Slug], Field(min_length=2, max_length=3)]


class OpenBike(Input):
    bike: Slug


navigation: dict[str, tuple[type[Input], str]] = {
    "filter_bikes": (
        BikeFilters,
        "Apply only the price and in-stock filters the visitor explicitly asked to see.",
    ),
    "compare_bikes": (
        CompareBikes,
        "Open a comparison of the two or three bicycles the visitor explicitly named and asked to compare.",
    ),
    "open_bike": (
        OpenBike,
        "Open the product page of the bicycle the visitor explicitly named and asked to open.",
    ),
}


def navigation_tools() -> list[ToolParam]:
    return [
        {
            "name": name,
            "input_schema": shape.model_json_schema(),
            "description": description,
        }
        for name, (shape, description) in navigation.items()
    ]


_courtesy = re.compile(
    r"^(?:please |could you |can you |hay |giup minh )"
    r"|(?: (?:giup|cho) (?:minh|em|toi)| nhe|,? please| for me)$"
)
_price = (
    r"(?:(?:tam )?duoi|toi da|re hon|under|below|up to|less than|cheaper than) "
    r"(?P<price>[0-9]{1,3})\s*(?:million|trieu|tr|m)(?: vnd| dong)?"
)
_stock = r"(?:in[- ]stock|con hang|con xe)"
_filter = re.compile(
    r"(?:(?:filter|show(?: me)?|find(?: me)?|look for|loc|hien|tim|xem|cho (?:minh|em|toi) xem) "
    r"|(?P<availability>co |do you have |are there )|(?:any |what |which )?)"
    r"(?:(?:the|any|some|may|nhung|cac) )?(?P<leading>in-stock )?"
    r"(?:bikes|bicycles|xe dap|xe)(?: nao)?(?: that are| are| do you have)?"
    rf"(?: (?P<stock>{_stock}))?(?: (?:and |va )?{_price})?(?: (?:and |va )?(?P<trailing>{_stock}))?"
    rf"(?(availability)(?: khong)?)"
)
_verbs = {
    "compare_bikes": r"compare(?: for me)?(?: the)?|so sanh(?: giup (?:minh|em|toi))?",
    "open_bike": r"open|mo",
}
_separators = (
    re.compile(r"(?=(,\s*))"),
    re.compile(r"(?=(,\s*(?:and|va) | (?:and|va|voi|with|vs\.?) ))"),
)


def _bike_names(locale: Language) -> dict[str, str]:
    with Session(database_engine()) as db:
        db.execute(text("SET LOCAL statement_timeout = '2s'"))
        return {
            str(item["slug"]): " ".join(fold(str(item["name"])).split())
            for item in goods(db, locale)
            if item["kind"] == "bike"
        }


def _bike_candidates(
    label: str, names: dict[str, str], *, allow_short: bool
) -> list[str]:
    candidates = [slug for slug, name in names.items() if label == name]
    if (
        not candidates
        and allow_short
        and len(label) >= 3
        and any(char.isalpha() for char in label)
    ):
        pattern = re.compile(rf"(?<!\w){re.escape(label)}(?!\w)")
        candidates = [slug for slug, name in names.items() if pattern.search(name)]
    return candidates


def _comparison_options(
    request: str, names: dict[str, str], remaining: int
) -> Iterator[tuple[str, ...]]:
    for slug in _bike_candidates(request, names, allow_short=True):
        yield (slug,)
    if remaining > 1:
        for pattern in _separators:
            for separator in pattern.finditer(request):
                start, end = separator.span(1)
                candidates = _bike_candidates(request[:start], names, allow_short=True)
                if not candidates:
                    continue
                for tail in _comparison_options(request[end:], names, remaining - 1):
                    for slug in candidates:
                        yield (slug, *tail)


def navigation_args(
    name: str, raw: object, message: str, locale: Language
) -> dict[str, object] | None:
    request = _courtesy.sub("", " ".join(fold(message).split()).rstrip(".!?"))
    try:
        action = navigation[name][0].model_validate(raw)
    except ValidationError:
        return None
    if isinstance(action, BikeFilters):
        if not (matched := _filter.fullmatch(request)):
            return None
        stock_count = sum(
            bool(matched[key]) for key in ("leading", "stock", "trailing")
        )
        if stock_count > 1:
            return None
        stock = True if stock_count else None
        price = int(matched["price"]) * 1_000_000 if matched["price"] else None
        if action.in_stock is not stock or action.max_price_vnd != price:
            return None
        return action.model_dump(exclude_none=True) or None
    if not (matched := re.fullmatch(rf"(?:{_verbs[name]}) (.+)", request)):
        return None
    names = _bike_names(locale)
    if isinstance(action, OpenBike):
        candidates = _bike_candidates(matched[1], names, allow_short=False)
        return action.model_dump() if candidates == [action.bike] else None
    if isinstance(action, CompareBikes) and len(set(action.bikes)) == len(action.bikes):
        resolved: tuple[str, ...] | None = None
        for option in _comparison_options(matched[1], names, 3):
            if len(option) < 2 or len(set(option)) != len(option):
                continue
            if resolved is not None and resolved != option:
                return None
            resolved = option
        if resolved == tuple(action.bikes):
            return action.model_dump()
    return None
