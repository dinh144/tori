"""What each look-up of the assistant found, as the visitor may read it.

Only counts, public names and sizes of the real result go out. The page writes the
words, so nothing here comes from the model.
"""

from datetime import UTC, datetime

from pydantic import JsonValue

from tori.assistant_grounding import Grounding
from tori.assistant_tools import MOST_HITS, ToolResult


def outcome(
    name: str, result: ToolResult, grounding: Grounding
) -> dict[str, JsonValue]:
    found: dict[str, JsonValue] = {}
    empty = False
    match result.facts:
        case {"error": "sign_in_to_view_orders"}:
            return {"state": "empty", "sign_in": True}
        case {"error": "unknown_sku_or_store"}:
            return {"state": "empty"}
        case {"error": _}:
            return {"state": "failed"}
        case {"sku": str(sku), "available_by_store": dict(stores)}:
            found = {"options": dict(result.options or {}), "stores": stores}
            if slug := grounding.skus.get(sku):
                found["names"] = [grounding.products[slug].name]
        case {"chart": {"name": str(chart)}, "matches": list(matches)}:
            found["sizes"] = [row["size"] for row in matches if isinstance(row, dict)]
            # The chart is the maker's, but its name is a bike that may be hidden here.
            named = {f"{grounding.catalogue[slug]} (" for slug in grounding.on_sale}
            if f"{chart} (".startswith(tuple(named)):
                found["names"] = [chart]
            empty = not matches
        case {"result": str(fit), "reason": _}:
            found["fit"] = fit
            empty = fit == "unknown"
        case {"stores": list(shops)}:
            found["names"] = [shop["name"] for shop in shops if isinstance(shop, dict)]
        case list(rows) if name in {"search_products", "get_my_orders"}:
            found = {"found": len(rows), "more": len(rows) == MOST_HITS}
            empty = not rows
        case list(rows):
            found["names"] = [row["name"] for row in rows if isinstance(row, dict)]
            empty = not rows
    if name in {"search_products", "get_products", "get_store_stock"}:
        found["at"] = datetime.now(UTC).isoformat()
    return {"state": "empty" if empty else "done", **found}
