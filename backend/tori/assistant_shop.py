"""The shop on one page: what every answer may need, read from the database at that moment.

A model that sees some of the goods takes them for all of them, and then says that the shop
has only one light. So each question brings a row for every product, with the size charts,
the workshop, the delivery fees and the points that hold right now.
shortcut: fits a shop of about 150 products, a larger one needs only the rows of the
departments that the question is about.
"""

import re
from collections import Counter, defaultdict
from collections.abc import Iterable
from dataclasses import dataclass
from itertools import combinations, pairwise

from pydantic import JsonValue
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from tori.assistant_delivery import Place, places, table, vnd, weekdays
from tori.assistant_grounding import generic, kinds_in
from tori.assistant_tools import recorded_weight
from tori.availability import sellable_quantity, sellable_variant
from tori.catalogue import Language
from tori.fit import Chart, charts
from tori.models import (
    Bike,
    DiscountPolicy,
    Inventory,
    Product,
    ProductTranslation,
    RewardRule,
    Service,
    Store,
    Variant,
)
from tori.support import schedule

departments = ("bike", "helmet", "accessory", "part", "tool", "wear", "electronics")
size_order = "XXS 2XS XS S S/M M M/L ML L L/XL XL XXL 2XL".split()  # noqa: SIM905
# Words of product names that people write for other reasons, some as abbreviations.
ordinary = {
    "in",
    "on",
    "al",
    "cf",
    "le",
    "sl",
    "tl",
    "ii",
    "xe",
    "bag",
    "day",
    "gel",
    "gen",
    "hoa",
    "key",
    "pro",
    "red",
    "set",
    "transfer",
}
_weighs = re.compile(r"(\d+(?:\.\d+)?)\s*kg", re.IGNORECASE)

Goods = dict[str, JsonValue]


@dataclass(frozen=True)
class Page:
    """The shop as the model reads it, and the parts of it that code needs."""

    text: str
    goods: list[Goods]
    rows: dict[str, str]  # The line of each product, by its slug.
    documents: list[str]  # Where a sum is a fee and a number of days is a deadline.
    places: list[Place]  # Where the shop sends to, with fees and days.


def goods(db: Session, locale: Language) -> list[Goods]:
    """Every product on sale, in the form that assistant_tools.details gives one."""
    left: dict[int, dict[str, int]] = defaultdict(dict)
    counted = (
        select(Inventory.variant_id, Store.code, func.sum(sellable_quantity()))
        .join(Store, Store.id == Inventory.store_id)
        .join(Variant, Variant.id == Inventory.variant_id)
        .join(Product, Product.id == Variant.product_id)
        .group_by(Inventory.variant_id, Store.code)
    )
    for variant_id, store, count in db.execute(counted):
        left[variant_id][store] = int(count)
    variants: dict[int, list[JsonValue]] = defaultdict(list)
    for variant in db.scalars(
        select(Variant).join(Product).where(sellable_variant()).order_by(Variant.sku)
    ):
        variants[variant.product_id].append(
            {
                "sku": variant.sku,
                "price_vnd": variant.price_vnd,
                "options": {k: v for k, v in variant.options.items() if v},
                "available": sum(left[variant.id].values()),
                "available_by_store": dict(left[variant.id]),
                "weight_grams": variant.weight_grams,
            }
        )
    rows = db.execute(
        select(Product, ProductTranslation.name, ProductTranslation.description)
        .outerjoin(Bike, Product.bike_id == Bike.id)
        .join(ProductTranslation, ProductTranslation.product_id == Product.id)
        .where(
            Product.lifecycle == "active",
            or_(Product.bike_id.is_(None), Bike.published),
            ProductTranslation.locale == locale,
        )
        # Equal prices keep one order, so the prompt stays the same and its cache is used.
        .order_by(Product.slug)
    )
    found: list[Goods] = []
    for product, name, description in rows:
        if not (options := variants[product.id]):
            continue
        prices = [price for item in options if (price := _number(item, "price_vnd"))]
        entry: Goods = {
            "slug": product.slug,
            "kind": product.kind,
            "category": product.category,
            "name": name,
            "description": description,
            "from_price_vnd": min(prices, default=None),
            "available": sum(_number(item, "available") for item in options),
            "specs": product.specs,
            "variants": options,
        }
        # Without its weight nobody can tell what sending it costs: checkout refuses it.
        entry["delivery"] = all(_number(item, "weight_grams") for item in options)
        grams = {_number(item, "weight_grams") for item in options} - {0}
        if weight := recorded_weight(product.provenance):
            entry["recorded_weight"] = weight
        elif grams:
            kilograms = (f"{one / 1000:g}" for one in sorted(grams))
            entry["recorded_weight"] = f"{'-'.join(kilograms)} kg"
        found.append(entry)
    # The cheapest first, for that is what people ask for most.
    return sorted(
        found,
        key=lambda one: (
            departments.index(str(one["kind"])),
            str(one["category"]),
            _number(one, "from_price_vnd") or float("inf"),
        ),
    )


def _number(item: JsonValue, key: str) -> int:
    value = item.get(key) if isinstance(item, dict) else None
    return value if isinstance(value, int) else 0


def _terms(text: str) -> set[str]:
    """What can name a product: its words, and with a neighbour, as in "talon 1"."""
    words = re.findall(r"\w+", text.lower())
    telling = {word for word in words if len(word) > 1 and not word.isdigit()}
    telling -= generic | ordinary
    return telling | {
        f"{one} {two}" for one, two in pairwise(words) if {one, two} & telling
    }


def named_in(question: str, every: list[Goods]) -> list[str]:
    """The products that a question seems to name, the likeliest first.

    "escape" stands in two names and says a lot, "giant" stands in thirty and says little.
    """
    names = {str(one["slug"]): _terms(str(one["name"])) for one in every}
    common = Counter(term for terms in names.values() for term in terms)
    # "fx2" is "fx 2", too.
    asked = _terms(question) | _terms(
        re.sub(r"\b([a-z]{2,})(\d)\b", r"\1 \2", question)
    )
    score = {
        slug: sum(1 / common[term] for term in terms & asked)
        for slug, terms in names.items()
    }
    likely = [slug for slug, points in score.items() if points >= 0.3]
    # "Escape Disc 2" is not also about the Escape Fender Set.
    return sorted(
        (
            slug
            for slug in likely
            if not any(names[slug] & asked < names[one] & asked for one in likely)
        ),
        key=lambda slug: -score[slug],
    )


_nth = {
    0: r"(?:thứ|thu|số|so) (?:nhất|nhat|một|mot|1)|đầu(?: tiên)?|dau(?: tien)?|first",
    1: r"(?:thứ|thu|số|so) (?:hai|2)|second",
    2: r"(?:thứ|thu|số|so) (?:ba|3)|third",
    3: r"(?:thứ|thu|số|so) (?:tư|tu|bốn|bon|4)|fourth",
    -1: r"cuối(?: cùng)?|cuoi(?: cung)?|last",
}
_a_piece = (
    r"(?:con|cái|cai|chiếc|chiec|xe|mẫu|mau|món|mon|loại|loai|mũ|khóa|khoá|đèn|the)"
)


_this = re.compile(rf"\b{_a_piece}\s+(?:này|nay)\b|\bthis\b", re.IGNORECASE)
_that = re.compile(
    rf"\b{_a_piece}\s+(?:đó|ấy)\b|\bnó\b|\b(?:it|that one)\b", re.IGNORECASE
)


def pointed_at(
    question: str, shown: list[list[str]], here: str | None = None
) -> list[str]:
    """What "this one" and "the second one" are.

    shown: the products of the answers so far, newest first. here: that of the open page.
    """
    last = shown[0][0] if shown and len(shown[0]) == 1 else None
    one = None
    if _this.search(question):
        one = here or last
    elif _that.search(question):
        one = last or here
    found = [one] if one else []
    for place, words in _nth.items():
        if re.search(rf"\b{_a_piece}\s+(?:{words})\b(?! của)", question, re.IGNORECASE):
            lists = [one for one in shown if len(one) > max(place, 0)]
            if lists:
                found.append(max(lists, key=lambda one: len(one) > 1)[place])
    return found


def _maker(product: Goods) -> str:
    return str(product["name"]).partition(" ")[0]


def of_a_maker(question: str, every: list[Goods]) -> list[Goods]:
    """The goods of the makers that a question names, a dozen at most."""
    makers = {
        maker
        for maker in map(_maker, every)
        if re.search(rf"\b{re.escape(maker)}\b", question, re.IGNORECASE)
    }
    return [one for one in every if _maker(one) in makers][:12]


def not_sold(question: str, every: list[Goods]) -> list[str]:
    """ "Marlin 5" when only the Marlin 6 is sold: people take the number for a detail."""
    names = [str(one["name"]).casefold().split() for one in every]
    models = {
        word for one in every for word in _terms(str(one["name"]).partition(" ")[2])
    }
    found = []
    for match in re.finditer(
        r"\b([^\W\d]{2,}) (\d{1,2})(?:\.0)?(?![\w.,]*\d)\b", question
    ):
        word, number = match[1].casefold(), match[2]
        if word in models and not any(
            word in name and {number, f"{number}.0"} & set(name) for name in names
        ):
            found.append(match[0])
    return found


def of_a_kind(question: str, every: list[Goods]) -> list[Goods]:
    """The helmets when it asks about helmets. A dozen at most, the cheapest first."""
    asked = kinds_in(question)
    found = [
        one for one in every if f"{one['kind']}/{one['category']}".startswith(asked)
    ]
    unpriced = [one for one in found if not one["from_price_vnd"]]
    return [*_by_price(found), *unpriced][:12] if asked else []


def price_difference(compared: list[Goods]) -> list[str]:
    """Which costs how much more, so that nobody has to subtract while a visitor waits."""
    prices = {str(one["name"]): _number(one, "from_price_vnd") for one in compared}
    known = sorted((price, name) for name, price in prices.items() if price)
    return [
        f"{dear} costs {vnd(high - low)} more than {cheap}"
        for (low, cheap), (high, dear) in combinations(known, 2)
        if high > low
    ]


def _priced(product: Goods) -> str:
    price = _number(product, "from_price_vnd")
    return f"{product['name']} {vnd(price) if price else '(no price)'}"


def _kilograms(product: Goods) -> float:
    """The recorded weight as a number: "From 8.8 kg" and "M - 11.81 kg" give the first."""
    found = _weighs.search(str(product.get("recorded_weight") or ""))
    return float(found[1]) if found else float("inf")


def _by_price(some: Iterable[Goods]) -> list[Goods]:
    """Those that have a price, the cheapest first."""
    priced = [one for one in some if one["from_price_vnd"]]
    return sorted(priced, key=lambda one: _number(one, "from_price_vnd"))


def at_a_glance(every: list[Goods]) -> list[str]:
    """What people ask to have compared. Code compares faster and does not miss a row."""
    bikes = _by_price(one for one in every if one["kind"] == "bike")
    children = [one for one in bikes if one["category"] == "kids"]
    adults = [one for one in bikes if one["category"] != "kids"]
    weighed = [one for one in adults if _kilograms(one) < float("inf")]
    counted = Counter(str(one["kind"]) for one in every)
    charged = [
        (int(found[1]), str(one["name"]))
        for one in bikes
        if (found := re.search(r"(\d{3,4}) ?Wh\b", str(one["specs"])))
    ]
    lines = {
        "How many products": ", ".join(
            f"{counted[kind]} {kind}" for kind in departments if counted[kind]
        ),
        "Bikes for adults, cheapest first": ", ".join(map(_priced, adults[:6])),
        "Bikes for children, cheapest first": ", ".join(map(_priced, children[:6])),
        "Bikes for adults, dearest": ", ".join(map(_priced, reversed(adults[-3:]))),
        "Bikes for adults, lightest by recorded weight": ", ".join(
            f"{one['name']} {_kilograms(one):g} kg"
            for one in sorted(weighed, key=_kilograms)[:4]
        ),
        "Electric bikes by battery": ", ".join(
            f"{name} {watt_hours} Wh" for watt_hours, name in sorted(charged)[::-1]
        ),
    }
    return [f"{title}: {told}" for title, told in lines.items() if told]


def for_money(words: str, every: list[Goods], group: list[Goods]) -> list[Goods]:
    """The goods that a sum was named for, the cheapest first: bikes, if the words name
    nothing else. Money for a bike is not for the helmets that they ask about now."""
    bikes = [one for one in every if one["kind"] == "bike"]
    meant = of_a_kind(words, every) or bikes
    return _by_price([one for one in group if one in meant] if group else meant)


def in_budget(some: list[Goods], every: list[Goods], amount: int) -> Goods:
    """What a budget buys of these goods, the best first, and the next ones above it.

    With too little for a bike they may mean something else: "có gì dưới 500k".
    """

    def offered(one: Goods) -> str:
        return _priced(one) + ("" if one["available"] else " (sold out)")

    def up_to_it(goods: list[Goods]) -> list[Goods]:
        fits = [one for one in goods if _number(one, "from_price_vnd") <= amount]
        return fits[-8:][::-1]

    what = "bikes" if some[0]["kind"] == "bike" else "goods"
    fits = up_to_it(some)
    above = [one for one in some if _number(one, "from_price_vnd") > amount]
    told: Goods = {
        "budget": vnd(amount),
        f"{what}_up_to_it": [offered(one) for one in fits],
        f"next_{what}_above_it": [offered(one) for one in above[:3]],
    }
    if what == "bikes" and not fits:
        others = _by_price(one for one in every if one["kind"] != "bike")
        told["other_goods_up_to_it"] = [
            f"{offered(one)} ({one['kind']}/{one['category']})"
            for one in up_to_it(others)
        ]
    return told


def sizes_for(every: list[Goods], height_cm: int) -> Goods:
    """Which models have a size for a height, by the charts of the makers."""
    fits: list[JsonValue] = []
    none: list[JsonValue] = []
    other: list[JsonValue] = []
    sold = {chart.name: product for chart, product in _charted(every)}
    for kind, chart in charts.items():
        sizes = " or ".join(
            row.size for row in chart.ranges if row.min_cm <= height_cm <= row.max_cm
        )
        if product := sold.get(chart.name):
            left = "in stock" if product["available"] else "sold out"
            price = vnd(_number(product, "from_price_vnd"))
            low, high = chart.ranges[0].min_cm, chart.ranges[-1].max_cm
            if sizes:
                fits.append(f"{product['name']}: {sizes}, {left}, {price}")
            else:
                none.append(f"{product['name']}: its sizes are for {low}-{high} cm")
        elif sizes:
            other.append(f"{chart.name}, a {kind} bike not sold here: {sizes}")
    return {
        "height_cm": height_cm,
        "fits": fits,
        "no_size_of": none,
        "for_orientation_only": other,
        "all_other_models": "no chart, so nobody can say which size fits",
    }


def _charted(every: list[Goods]) -> list[tuple[Chart, Goods]]:
    """The size charts of the models that the shop sells. "(2025)" is the model year."""
    by_name = {str(one["name"]): one for one in every}
    return [
        (chart, by_name[name])
        for chart in charts.values()
        if (name := chart.name.partition(" (")[0]) in by_name
    ]


def _place(size: str) -> tuple[int, str]:
    first = size.split(" ")[0].upper()
    return (size_order.index(first) if first in size_order else 99, size)


def row(product: Goods, stores: Iterable[str]) -> str:
    """One line: slug, name, type, price, weight, how it can be had, and what is left."""
    variants = product["variants"]
    assert isinstance(variants, list)
    lowest = _number(product, "from_price_vnd")
    by_size: dict[str, list[str]] = defaultdict(list)
    for item in variants:
        assert isinstance(item, dict)
        options, counts = item["options"], item["available_by_store"]
        assert isinstance(options, dict) and isinstance(counts, dict)
        told = [str(options.get("finish") or "")]
        told.append("+".join(str(counts.get(store, 0)) for store in stores))
        if (price := _number(item, "price_vnd")) != lowest:
            told.append(f"({vnd(price)})")
        by_size[str(options.get("size") or "")].append(" ".join(filter(None, told)))
    left = "; ".join(
        f"{size}: {', '.join(by_size[size])}" if size else ", ".join(by_size[size])
        for size in sorted(by_size, key=_place)
    )
    parts = [
        str(product["slug"]),
        str(product["name"]),
        f"{product['kind']}/{product['category']}",
        vnd(lowest) if lowest else "no price, ask staff",
        str(product.get("recorded_weight") or "weight not recorded"),
        "delivery or pickup" if product["delivery"] else "pickup only",
        left,
        str(product["description"]),
    ]
    return " | ".join(parts)


def briefly(product: Goods) -> Goods:
    """All that is recorded of one product, as the model reads it."""
    variants = product["variants"]
    assert isinstance(variants, list)
    kept = ("sku", "price_vnd", "options", "available_by_store")
    return {
        **product,
        "delivery": "delivery or pickup" if product["delivery"] else "pickup only",
        "variants": [
            {key: item[key] for key in kept}
            for item in variants
            if isinstance(item, dict)
        ],
    }


_booked_on = {
    "test-ride": ", booked on /test-ride",
    "first-year-service": ", once for a bike bought here, booked on the order page",
}


def page(db: Session, locale: Language) -> Page:
    vi = locale == "vi"
    every = goods(db, locale)
    shops = list(db.scalars(select(Store).order_by(Store.id)))
    names = {store.id: store.name_vi if vi else store.name_en for store in shops}
    codes = [store.code for store in shops]
    rows = {str(product["slug"]): row(product, codes) for product in every}
    products = {
        "STORES": [
            f"{names[store.id]} (code {store.code}), with a workshop" for store in shops
        ]
        + [
            "Street addresses and phone numbers are not published.",
            "The opening hours of each day are on /stores, not here.",
        ],
        "AT A GLANCE, worked out from the products below": at_a_glance(every),
        "PRODUCTS: everything the shop sells. slug | name | type | price | weight | "
        f"how to get it | sizes, colours and stock ({'+'.join(names.values())}) | "
        "what it is": list(rows.values()),
    }
    sent_to = places(db, names)
    terms = {
        "SIZE CHARTS: each holds for that model only": [
            f"{chart.name}: "
            + ", ".join(f"{r.size} {r.min_cm}-{r.max_cm} cm" for r in chart.ranges)
            for chart, _ in _charted(every)
        ],
        "WORKSHOP: services to book on /workshop, unless another page is named": [
            f"{service.name_vi if vi else service.name_en}: "
            f"{vnd(service.price_vnd) if service.price_vnd else 'free'}, "
            f"about {service.minutes} minutes{_booked_on.get(service.code, '')}"
            for service in db.scalars(
                select(Service).where(Service.active).order_by(Service.price_vnd)
            )
        ],
        "DELIVERY by the weight of the whole order": [
            *table(sent_to),
            "Nhận tại cửa hàng: miễn phí" if vi else "Store pickup: free",
        ],
        "POINTS AND CODES": rewards(db),
        "STAFF CHAT HOURS": staff_hours(db),
    }
    told = {
        title: "\n".join([title, *(f"- {line}" for line in lines)])
        for title, lines in {**products, **terms}.items()
        if lines
    }
    documents = [one for title, one in told.items() if title in terms]
    return Page("\n\n".join(told.values()), every, rows, documents, sent_to)


def rewards(db: Session) -> list[str]:
    told = []
    rule = db.scalar(select(RewardRule).order_by(RewardRule.version.desc()).limit(1))
    if rule and rule.earn_vnd and rule.redeem_vnd and rule.max_vnd:
        told.append(
            f"1 point for every {vnd(rule.earn_vnd)} paid. 1 point is worth "
            f"{vnd(rule.redeem_vnd)}. From {rule.min_points} points on they can be used, "
            f"for at most {rule.max_percent}% of an order and {vnd(rule.max_vnd)}. "
            f"Points expire after {rule.expires_days} days."
        )
    else:
        told.append("There is no points programme at the moment.")
    if policy := db.get(DiscountPolicy, 1):
        told.append(
            f"Discount codes take at most {policy.cap_bps / 100:g}% off an order."
        )
    return told


def staff_hours(db: Session) -> list[str]:
    week = schedule(db).week
    open_days = [
        f"{day} {shift.start}-{shift.end}"
        for day, shift in zip(weekdays, week, strict=True)
        if shift
    ]
    return [", ".join(open_days) or "Not published."]
