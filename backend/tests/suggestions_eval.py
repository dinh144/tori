"""Do the cart add-ons beat a plain best-seller list? Measured on held-out demo orders.

The orders are SIMULATED: `tori.demo_history` draws each basket from a fixed set of
goods that belong together. A rule that counts pairs is bound to find those sets again,
so a good score shows that the rule works, not that real customers would buy more.

From `backend/`, against a database filled by `python -m tori.demo --activity`:

    PYTHONPATH=. uv run --locked python tests/suggestions_eval.py

The newest quarter of the orders is held out. From each of them one item after the
other is hidden, and each rule names three products from the rest. It changes nothing.
"""

import sys
from collections.abc import Callable, Iterable
from datetime import datetime
from itertools import islice
from typing import NamedTuple
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from tori.db import database_engine
from tori.models import Order, Product
from tori.spec_fit import placement
from tori.suggestions import (
    Basket,
    Group,
    HostBike,
    Learned,
    past_baskets,
    plain,
    sellable,
    shelf,
    shown,
    suggest,
    together,
)

held_out_share = 0.25
Rule = Callable[[dict[int, Group], Basket], list[int]]


class Score(NamedTuple):
    asked: int
    # The hidden product itself, or any product of its group, was among the three.
    products: int
    groups: int


def scores(
    held_out: Iterable[Basket], rules: dict[str, Rule], group_of: dict[int, Group]
) -> dict[str, Score]:
    found = {name: Score(0, 0, 0) for name in rules}
    for basket in held_out:
        for hidden, group in basket.goods.items():
            rest = {key: value for key, value in basket.goods.items() if key != hidden}
            # Neither rule offers a bike, and an order of one item has no rest.
            if not rest or group[0] == "bike":
                continue
            for name, rule in rules.items():
                named = rule(rest, basket)
                old = found[name]
                found[name] = Score(
                    old.asked + 1,
                    old.products + (hidden in named),
                    old.groups + (group in {group_of[item] for item in named}),
                )
    return found


def measure(db: Session) -> dict[str, dict[str, Score]]:
    baskets = past_baskets(db)
    placed = {
        order_id: datetime.fromisoformat(at)
        for order_id, at in db.execute(
            select(Order.id, Order.snapshot["reserved_at"].astext).where(
                Order.id.in_(baskets)
            )
        )
    }
    ordered = sorted(baskets, key=lambda order_id: (placed[order_id], order_id))
    cut = round(len(ordered) * (1 - held_out_share))
    train = [baskets[order_id] for order_id in ordered[:cut]]
    test = [baskets[order_id] for order_id in ordered[cut:]]
    learned = Learned(train)
    goods = shelf(db, "en")
    on_sale = {
        good.product.id: good.product for group in goods.values() for good in group
    }
    group_of = {
        product.id: (product.kind, product.category) for product in on_sale.values()
    }
    products = {row.id: row for row in db.scalars(select(Product))}
    stock = sellable(db, products)
    owned: dict[UUID, set[int]] = {}
    for basket in train:
        owned.setdefault(basket.buyer, set()).update(
            product for product, group in basket.goods.items() if group[0] == "bike"
        )

    def hosts(have: dict[int, Group], basket: Basket) -> list[HostBike]:
        """The bike in the cart, else the ones this buyer had bought before."""
        ids = [product for product, group in have.items() if group[0] == "bike"]
        return [
            HostBike(products[item].slug, products[item].category, variant, [lot])
            for item in ids or sorted(owned.get(basket.buyer, set()))
            for variant, lot in islice(stock[item], 1)
        ]

    def ours(
        have: dict[int, Group], basket: Basket, *, basics: bool = True
    ) -> list[int]:
        bikes = hosts(have, basket)
        groups = {group: "" for group in have.values()}
        wanted = [*together(learned, groups), *(plain(groups, bikes) if basics else ())]
        slugs = {item.card.slug for item in suggest(db, goods, learned, bikes, wanted)}
        return [item for item, product in on_sale.items() if product.slug in slugs]

    ranking = sorted(on_sale, key=lambda item: (-learned.rank(item), item))

    def best_sellers(have: dict[int, Group], _: Basket) -> list[int]:
        return list(islice((item for item in ranking if item not in have), shown))

    def best_groups(have: dict[int, Group], _: Basket) -> list[int]:
        """Best sellers under our limits: one per group, nothing to mount."""
        named: dict[Group, int] = {}
        for item in ranking:
            group = group_of[item]
            if group not in have.values() and not placement(on_sale[item]):
                named.setdefault(group, item)
        return list(islice(named.values(), shown))

    rules: dict[str, Rule] = {
        "cart add-ons": ours,
        "add-ons without the plain rule": lambda have, basket: ours(
            have, basket, basics=False
        ),
        "best sellers": best_sellers,
        "best sellers, one per group, no mounts": best_groups,
    }
    mounted = {item for item, product in products.items() if placement(product)}
    return {
        f"all ({len(train)} orders learned, {len(test)} held out)": scores(
            test, rules, group_of
        ),
        "hidden item needs no mount": scores(
            [
                basket._replace(
                    goods={
                        item: group
                        for item, group in basket.goods.items()
                        if item not in mounted
                    }
                )
                for basket in test
            ],
            rules,
            group_of,
        ),
    }


def main() -> None:
    with Session(database_engine()) as db:
        if not all(basket.demo for basket in past_baskets(db).values()):
            sys.exit(
                "This database has orders of real customers: nothing was measured."
            )
        print(
            "SIMULATED orders from fixed sets of goods: this says nothing about sales."
        )
        for title, found in measure(db).items():
            print(f"\n{title}")
            for name, score in found.items():
                print(
                    f"  {name:40} product {score.products:3}/{score.asked}"
                    f" = {score.products / max(1, score.asked):5.1%}"
                    f"   group {score.groups / max(1, score.asked):5.1%}"
                )


if __name__ == "__main__":
    main()
