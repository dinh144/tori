"""The plan of the simulated shop history that `python -m tori.demo --activity` seeds.

Only a plan: who buys what, where and when, and how it ends. The same seed, end day,
size and catalogue always give the same plan. `demo_activity` carries it out.
"""

from collections import Counter
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta
from random import Random

from sqlalchemy import select
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session

from tori.models import Product, Variant
from tori.rates import local_time

default_seed = 2026
default_orders = 400
weeks = 26
# The staff accounts are this much older than the history.
staff_before = timedelta(days=14)
customer_count = 60
# The shop allows ten orders in half an hour from one address.
orders_per_customer = 9
store_codes = ("hcmc", "hanoi")

# What happens to the orders, with how many of each in a history of 400.
pickup_mix = {"collect": 177, "refuse": 16, "wait": 8, "refund": 12}
bike_mix = {"collect": 25, "wait": 8}
delivery_mix = {
    "deliver": 108,
    "missed": 10,
    "cancel": 18,
    "shipped": 10,
    "returned": 8,
}
# Still waiting on the shop or the customer: their deadlines must stay ahead.
open_outcomes = ("wait", "shipped")
# Where each outcome ends: the refund, else the shipment, else the payment state.
planned = {
    "collect": "cash_received",
    "refuse": "void",
    "wait": "cash_due",
    "refund": "succeeded",
    "deliver": "delivered",
    "missed": "delivered",
    "cancel": "cancelled",
    "shipped": "shipped",
    "returned": "returned",
}
late_share = 0.15
# Days an order may need after it is placed, so that it ends before the end day.
settling = {"cash_pickup": 4, "cash_delivery": 12}
return_days = 6

# Each kind of rider: the bikes they buy, and the goods they buy together.
bike_tastes = {
    "commuter": ("city", "folding", "e-bike"),
    "trail": ("mtb", "gravel"),
    "family": ("kids", "city"),
    "racer": ("road",),
}
pickup_tastes: dict[str, tuple[tuple[str, ...], ...]] = {
    "commuter": (
        ("lock", "light-set"),
        ("rear-rack", "bag"),
        ("helmet/adult", "gloves"),
        ("fender", "kickstand", "lube"),
        ("pannier", "rear-rack"),
        ("floor-pump",),
    ),
    "trail": (
        ("tyre", "inner-tube", "tyre-lever"),
        ("helmet/adult", "gloves"),
        ("brake-pads", "cleaner"),
        ("mini-pump", "inner-tube", "multi-tool"),
        ("pedals", "lube"),
    ),
    "family": (
        ("helmet/kids", "bottle", "bottle-cage"),
        ("helmet/kids", "kickstand"),
        ("child-seat", "helmet/kids"),
        ("floor-pump", "inner-tube"),
    ),
    "racer": (
        ("jersey", "bib-shorts", "socks"),
        ("shoes", "socks"),
        ("bar-tape", "cable"),
        ("helmet/road", "gloves"),
        ("cadence-sensor", "gps-computer"),
        ("cleaner", "lube", "chain"),
        ("jersey", "gloves"),
    ),
}
# The shop delivers for cash only accessories of a known weight, under a million dong
# with the fee. Goods it can not deliver are left out of these sets.
delivery_cap = 900_000
delivery_tastes: dict[str, tuple[tuple[str, ...], ...]] = {
    "commuter": (
        ("rear-rack", "bottle"),
        ("rear-rack", "bottle-cage-mount"),
        ("rear-light", "bottle-cage-mount"),
        ("lock", "bottle"),
    ),
    "trail": (
        ("bottle", "bottle-cage-mount"),
        ("bottle", "bottle-cage"),
        ("rear-light",),
    ),
    "family": (
        ("bottle", "bottle-cage-mount"),
        ("rear-rack", "kickstand"),
        ("bottle",),
    ),
    "racer": (
        ("bottle", "bottle-cage"),
        ("rear-light",),
        ("bottle", "bottle-cage-mount"),
    ),
}

# How busy each month is; riding falls in the wet months and rises to the year's end.
months = (1.2, 0.9, 1.0, 1.0, 1.0, 0.8, 0.75, 0.8, 1.0, 1.1, 1.3, 1.5)
tet = (date(2026, 2, 17), date(2027, 2, 6), date(2028, 1, 26))


def busy(day: date) -> float:
    """How many orders a day draws against an ordinary weekday."""
    share = months[day.month - 1] * (1.7 if day.weekday() >= 5 else 1.0)
    for new_year in tet:
        ahead = (new_year - day).days
        if 3 <= ahead <= 21:
            share *= 1.8
        elif -6 <= ahead < 3:
            share *= 0.2
    return share


@dataclass
class Plan:
    key: str
    customer: int
    store: str
    # Each sku with its quantity; the first is what a refund gives back.
    basket: dict[str, int]
    method: str
    outcome: str
    # None: an open order, placed a few days before the seed run.
    placed: datetime | None = None
    late_days: int = 0
    early_hours: int = 0
    bike: bool = False


@dataclass
class Receipt:
    store: str
    sku: str
    batch: int
    at: datetime
    units: int


@dataclass
class History:
    orders: list[Plan]
    receipts: list[Receipt]
    tastes: dict[int, str]
    # When each customer opened the account, and the staff before them all.
    joined: dict[int, datetime] = field(default_factory=dict)
    opened: datetime | None = None


def moment(day: date, hour: int, minute: int = 0) -> datetime:
    return datetime.combine(day, time(hour, minute), local_time)


def scaled(mix: dict[str, int], orders: int) -> list[str]:
    """The outcomes for a history of this size, at least one of each."""
    return [
        outcome
        for outcome, count in mix.items()
        for _ in range(max(1, round(count * orders / default_orders)))
    ]


def pick(
    rng: Random, goods: dict[str, dict[str, int]], sets: tuple[tuple[str, ...], ...]
) -> dict[str, int]:
    """One set of goods that belong together, those this shop sells."""
    sold = [
        kept for names in sets if (kept := [name for name in names if goods.get(name)])
    ]
    assert sold, "the catalogue has none of the demo goods: run python -m tori.demo"
    # Tubes go in pairs, one for each wheel.
    return {
        rng.choice(sorted(goods[name])): 2 if name == "inner-tube" else 1
        for name in rng.choice(sold)
    }


def plan_history(
    engine: Engine, until: date, seed: int = default_seed, orders: int = default_orders
) -> History:
    """Everything the seed adds in the weeks before `until`, in a fixed order."""
    rng = Random(seed)
    with Session(engine) as db:
        rows = db.execute(
            select(
                Variant.sku,
                Product.kind,
                Product.category,
                Variant.price_vnd,
                Variant.weight_grams,
            )
            .join(Product, Product.id == Variant.product_id)
            .where(
                Product.lifecycle == "active",
                ~Variant.archived,
                Variant.price_vnd.is_not(None),
            )
            .order_by(Variant.sku)
        ).all()
    goods: dict[str, dict[str, int]] = {}
    bikes: dict[str, dict[str, int]] = {}
    accessories: dict[str, dict[str, int]] = {}
    for sku, kind, category, price, weight in rows:
        if kind == "bike":
            bikes.setdefault(category, {})[sku] = price or 0
            continue
        name = f"helmet/{category}" if kind == "helmet" else category
        goods.setdefault(name, {})[sku] = price or 0
        if kind == "accessory" and weight is not None:
            accessories.setdefault(name, {})[sku] = price or 0
    prices = {sku: price or 0 for sku, _, _, price, _ in rows}

    names = list(bike_tastes)
    tastes = {
        number: rng.choices(names, (4, 2, 2, 3))[0]
        for number in range(1, customer_count + 1)
    }
    # Some come often, most a few times.
    keen = {number: rng.choice((1, 1, 2, 3)) for number in tastes}
    start = until - timedelta(weeks=weeks)
    days = [start + timedelta(days=count) for count in range(weeks * 7)]

    drafts = [
        ("cash_delivery", "", outcome) for outcome in scaled(delivery_mix, orders)
    ]
    drafts += [("cash_pickup", "", outcome) for outcome in scaled(pickup_mix, orders)]
    drafts += [("cash_pickup", "bike", outcome) for outcome in scaled(bike_mix, orders)]
    bought: Counter[int] = Counter()
    riders: set[int] = set()
    plans: list[Plan] = []
    for method, wants, outcome in drafts:
        # One bike each, so that its repairs and warranty tell one story.
        new = [number for number in tastes if not (wants and number in riders)]
        # In a large history a bike may be the tenth order, which the shop still takes.
        free = [number for number in new if bought[number] < orders_per_customer] or new
        customer = rng.choices(free, [keen[number] for number in free])[0]
        bought[customer] += 1
        taste = tastes[customer]
        if method == "cash_delivery":
            while True:
                basket = pick(rng, accessories, delivery_tastes[taste])
                if sum(prices[sku] * n for sku, n in basket.items()) < delivery_cap:
                    break
        elif wants:
            riders.add(customer)
            kinds = [kind for kind in bike_tastes[taste] if bikes.get(kind)]
            frames = bikes[rng.choice(kinds)] if kinds else next(iter(bikes.values()))
            # Cheaper bikes sell more often.
            choice = sorted(frames, key=lambda sku: (frames[sku], sku))
            frame = rng.choices(
                choice, [1 / (place + 1) for place in range(len(choice))]
            )
            basket = {frame[0]: 1}
            if rng.random() < 0.6:
                basket |= pick(rng, goods, pickup_tastes[taste])
        else:
            basket = pick(rng, goods, pickup_tastes[taste])
        placed = None
        late = early = 0
        if outcome not in open_outcomes:
            room = settling[method] + (return_days if outcome == "refund" else 0)
            fit = days[: -room or None]
            day = rng.choices(fit, [busy(day) for day in fit])[0]
            placed = moment(day, rng.randint(8, 20), rng.randint(0, 59))
            early = rng.randint(1, 5)
            if method == "cash_delivery" and rng.random() < late_share:
                late = rng.randint(1, 4)
        # Even customers live in one city, odd ones in the other.
        store = store_codes[customer % 2]
        plans.append(
            Plan(
                "",
                customer,
                store,
                basket,
                method,
                outcome,
                placed,
                late,
                early,
                bool(wants),
            )
        )

    last = moment(until, 0)
    plans.sort(key=lambda plan: plan.placed or last)
    for number, plan in enumerate(plans, start=1):
        plan.key = f"demo-activity-order-{number:03}"

    # Two deliveries of goods to each shop, each enough for the weeks that follow.
    needed: Counter[tuple[int, str, str]] = Counter()
    half = moment(start + timedelta(weeks=weeks // 2), 0)
    for plan in plans:
        batch = int(plan.placed is None or plan.placed >= half)
        for sku, units in plan.basket.items():
            needed[batch, plan.store, sku] += units
    receipts = [
        Receipt(
            store,
            sku,
            batch,
            moment(start + timedelta(weeks=batch * weeks // 2, days=-1), 8),
            units,
        )
        for (batch, store, sku), units in sorted(needed.items())
    ]
    joined = {}
    for number in tastes:
        first = min(
            (plan.placed for plan in plans if plan.customer == number and plan.placed),
            default=last,
        )
        # Open orders are up to four days old, whatever else the customer bought.
        first = min(first, last - timedelta(days=5))
        joined[number] = first - timedelta(days=rng.randint(0, 9), minutes=30)
    return History(plans, receipts, tastes, joined, moment(start - staff_before, 8))
