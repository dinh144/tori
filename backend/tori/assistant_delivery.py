"""What sending costs and how long it takes, for the places that a text names."""

import re
import unicodedata
from collections import defaultdict
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass

from pydantic import JsonValue
from sqlalchemy import select
from sqlalchemy.orm import Session

from tori.models import DeliveryCoverage, DeliveryLocality, ShippingWeightBand

weekdays = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")
_saigon = re.compile(
    r"\b(?:tp\.?\s*)?(?:hcmc?|sài gòn|sai gon|saigon)\b", re.IGNORECASE
)
_sending = re.compile(
    r"\b(?:giao|ship\w*|gửi|gui|phí|phi|vận chuyển|van chuyen|về|ve|deliver\w*|send\w*)\b",
    re.IGNORECASE,
)
# "From the shop in Hanoi": what comes next is not where the parcel goes.
_sent_from = re.compile(
    r"\b(?:từ|from)\s+(?:(?:cửa hàng|kho|the|store|shop|in|tp\.?|thành phố|tỉnh)\s+)*$"
)


def vnd(amount: int) -> str:
    return f"{amount:,}".replace(",", ".") + " VND"


@dataclass(frozen=True)
class Place:
    name: str  # "Thành phố Cần Thơ"
    bands: tuple[tuple[int, int], ...]  # Up to how many grams, and the fee for that.
    days: tuple[str, ...]  # "3 days from Hà Nội"

    @property
    def terms(self) -> str:
        fees = (f"up to {grams / 1000:g} kg {vnd(fee)}" for grams, fee in self.bands)
        return "; ".join([*fees, *self.days])

    def fee(self, grams: int) -> int | None:
        return next((fee for limit, fee in self.bands if grams <= limit), None)


def places(db: Session, names: Mapping[int, str]) -> list[Place]:
    """Every place that the shop sends to. The names are those of the stores."""
    bands: dict[str, list[tuple[int, int]]] = defaultdict(list)
    for band in db.scalars(
        select(ShippingWeightBand)
        .where(ShippingWeightBand.active)
        .order_by(ShippingWeightBand.max_weight_grams)
    ):
        bands[band.locality].append((band.max_weight_grams, band.fee_vnd))
    days: dict[str, list[str]] = defaultdict(list)
    for route in db.scalars(
        select(DeliveryCoverage)
        .where(DeliveryCoverage.active)
        .order_by(DeliveryCoverage.store_id)
    ):
        told = f"{route.lead_days} days from {names[route.store_id]}"
        if route.fee_vnd:
            told += f" (plus {vnd(route.fee_vnd)})"
        if len(route.service_days) < 7:
            told += f", only {', '.join(weekdays[day] for day in route.service_days)}"
        days[route.locality].append(told)
    return [
        Place(row.name_vi or row.code, tuple(bands[row.code]), tuple(days[row.code]))
        for row in db.scalars(
            select(DeliveryLocality)
            .where(DeliveryLocality.active)
            .order_by(DeliveryLocality.code)
        )
        if days[row.code]
    ]


def table(every: Iterable[Place]) -> list[str]:
    """One line for all places that have the same terms."""
    together: dict[str, list[str]] = defaultdict(list)
    for place in every:
        together[place.terms].append(place.name)
    return [f"{', '.join(names)}: {terms}" for terms, names in together.items()]


def _plain(text: str) -> str:
    split = unicodedata.normalize("NFD", text.replace("đ", "d"))
    return "".join(char for char in split if not unicodedata.combining(char))


def destinations(text: str, every: Iterable[Place]) -> list[Place]:
    """The places that a text sends to, with their accents or in a text without any."""
    lower = text.casefold()
    said = _saigon.sub("hồ chí minh", lower)
    bare = _plain(said) if _plain(lower) == lower else ""
    found = []
    for place in every:
        name = place.name.casefold().removeprefix("thành phố ").removeprefix("tỉnh ")
        for words, where in ((name, said), (_plain(name), bare)):
            named = re.search(rf"\b{re.escape(words)}\b", where)
            if named and not _sent_from.search(where[: named.start()]):
                found.append(place)
                break
    return found


def wanted_at(said: Sequence[str], every: Sequence[Place]) -> list[Place]:
    """Where the newest message, or else the one before it, wants something sent."""
    if not any(_sending.search(one) for one in said[:2]):
        return []
    return next(filter(None, (destinations(one, every) for one in said[:2])), [])


def sent(
    place: Place, products: Iterable[Mapping[str, JsonValue]]
) -> dict[str, JsonValue]:
    """The terms of a place, and what it costs to send one of each product there."""
    fees: dict[str, JsonValue] = {}
    for one in products:
        variants = one["variants"]
        weights = [
            item["weight_grams"]
            for item in (variants if isinstance(variants, list) else [])
            if isinstance(item, dict)
        ]
        grams = [weight for weight in weights if isinstance(weight, int)]
        # A fee of 0 is free delivery; None is too heavy for this place.
        costs = sorted({fee for one in grams if (fee := place.fee(one)) is not None})
        if not one["delivery"] or not grams:
            fees[str(one["name"])] = "pickup only"
        elif not costs:
            fees[str(one["name"])] = "too heavy, pickup only"
        else:
            fees[str(one["name"])] = " - ".join(map(vnd, costs))
    return {"to": place.name, "terms": place.terms, "fee_for_one": fees}
