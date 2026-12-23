from typing import Any

import pytest
from pydantic import JsonValue

from tori.assistant_grounding import Grounding
from tori.assistant_tools import MOST_HITS, ToolResult
from tori.assistant_trace import outcome
from tori.fit import find_fit

ESCAPE: dict[str, JsonValue] = {
    "slug": "giant-escape-disc-2",
    "name": "Giant Escape Disc 2",
    "variants": [{"sku": "ESCAPE-M", "price_vnd": 14_790_000, "options": {}}],
}


def seen(
    name: str,
    facts: JsonValue,
    on_sale: bool = True,
    called: str = "Giant Escape Disc 2",
) -> dict[str, Any]:
    grounding = Grounding(catalogue={"giant-escape-disc-2": called})
    if on_sale:
        grounding.on_sale = set(grounding.catalogue)
        grounding.read([ESCAPE])
    found = outcome(
        name, ToolResult(facts, options={"size": "M", "finish": "Black"}), grounding
    )
    assert ("at" in found) == ("stock" in name or "products" in name) or (
        found["state"] != "done"
    )
    found.pop("at", None)
    return found


@pytest.mark.parametrize(
    ("name", "facts", "expected"),
    [
        ("search_products", [], {"state": "empty", "found": 0, "more": False}),
        (
            "search_products",
            [ESCAPE] * MOST_HITS,
            {"state": "done", "found": 8, "more": True},
        ),
        ("get_products", [ESCAPE], {"state": "done", "names": [ESCAPE["name"]]}),
        ("get_products", [], {"state": "empty", "names": []}),
        (
            "get_store_stock",
            {"sku": "ESCAPE-M", "available_by_store": {"hcmc": 2, "hanoi": 0}},
            {
                "state": "done",
                "options": {"size": "M", "finish": "Black"},
                "stores": {"hcmc": 2, "hanoi": 0},
                "names": [ESCAPE["name"]],
            },
        ),
        ("get_store_stock", {"error": "unknown_sku_or_store"}, {"state": "empty"}),
        ("get_my_orders", {"error": "invalid_tool_arguments"}, {"state": "failed"}),
        (
            "check_part_fit",
            {"result": "unknown", "reason": "exact_stock_lots_required"},
            {"state": "empty", "fit": "unknown"},
        ),
        (
            "propose_cart_item",
            {"sku": "ESCAPE-M", "unit_vnd": 1, "quantity": 1, "state": "awaiting"},
            {"state": "done"},
        ),
        ("handover_to_staff", {"state": "staff_link_shown"}, {"state": "done"}),
    ],
)
def test_a_step_tells_the_real_result(
    name: str, facts: JsonValue, expected: dict[str, JsonValue]
) -> None:
    assert seen(name, facts) == expected


def test_a_size_step_does_not_name_a_bike_that_is_not_on_sale() -> None:
    chart = find_fit("city", 172).model_dump(mode="json")
    assert seen("find_size", chart) == {
        "state": "done",
        "sizes": ["M"],
        "names": ["Giant Escape Disc 2 (2025)"],
    }
    assert seen("find_size", chart, on_sale=False) == {"state": "done", "sizes": ["M"]}
    sibling = seen("find_size", chart, called="Giant Escape Disc")
    assert sibling == {"state": "done", "sizes": ["M"]}
    short = find_fit("city", 120).model_dump(mode="json")
    assert seen("find_size", short)["state"] == "empty"
