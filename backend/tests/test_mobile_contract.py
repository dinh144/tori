"""The Android app reads these parts of the API. Its own test compares its classes with the saved copy.

Write the copy again after a wanted change: uv run --locked python -m tests.test_mobile_contract
Then run the tests in mobile/ and change the app's classes to match.
"""

import json
from pathlib import Path
from typing import Any

from tori.main import app

copy = Path(__file__).parents[2] / "mobile/app/src/test/resources/openapi.json"
paths = (
    "/api/bikes",
    "/api/bikes/{slug}",
    "/api/services",
    "/api/stores",
    "/api/stock",
    "/api/zones",
    "/api/delivery-estimate",
    "/api/pickup-slots",
    "/api/products",
    "/api/products/{slug}",
    "/api/cart",
    "/api/me",
    "/api/me/orders",
    "/api/orders/{order_id}",
    "/api/orders/{order_id}/trips",
    "/api/orders/{order_id}/warranty",
    "/api/test-rides/bikes",
    "/api/workshop/availability",
    "/api/bookings/{booking_id}",
    "PUT /api/cart/lines/{sku}",
    "DELETE /api/cart/lines/{sku}",
    "DELETE /api/cart/services/{service_id}",
    "POST /api/auth/login",
    "POST /api/auth/two-step",
    "POST /api/logout",
    "POST /api/bookings/assessment-session",
    "POST /api/bookings/assessments",
    "POST /api/bookings/test-rides",
    "POST /api/cart/services",
    "POST /api/workshop/suggestion",
    "DELETE /api/chat/history",
    "POST /api/chat/proposals/{proposal_id}/confirm",
    "POST /api/chat/turns/{turn_id}/rating",
    "POST /api/orders/{order_id}/returns",
    "POST /api/orders/{order_id}/return-photos",
    "POST /api/orders/{order_id}/warranty-requests",
)


def bare(node: Any) -> Any:
    """Keep what a reader of the answer depends on: names, types and nullability."""
    if isinstance(node, dict):
        return {
            key: {name: bare(item) for name, item in value.items()}
            if key == "properties"
            else bare(value)
            for key, value in node.items()
            if key in ("type", "anyOf", "items", "properties", "required", "$ref")
        }
    return [bare(item) for item in node] if isinstance(node, list) else node


def answer(call: dict[str, Any]) -> Any:
    """The schema of a successful answer; null when it has no body."""
    done = next(item for code, item in call["responses"].items() if code[0] == "2")
    return (
        bare(done["content"]["application/json"]["schema"])
        if done.get("content")
        else None
    )


def contract() -> dict[str, Any]:
    spec = app.openapi()
    everything = spec["components"]["schemas"]
    calls = {}
    for name in paths:
        method, _, path = name.rpartition(" ")
        calls[name] = spec["paths"][path][method.lower() or "get"]
    answers = {name: answer(call) for name, call in calls.items()}
    bodies = {
        name: bare(call["requestBody"]["content"]["application/json"]["schema"])
        for name, call in calls.items()
        if "requestBody" in call
    }
    schemas: dict[str, Any] = {}
    text = json.dumps([answers, bodies])
    while missing := [
        name
        for name in everything
        if name not in schemas and f'schemas/{name}"' in text
    ]:
        schemas |= {name: bare(everything[name]) for name in missing}
        text = json.dumps([answers, bodies, schemas])
    return {
        "parameters": {
            name: {
                item["name"]: item["required"] for item in call.get("parameters", [])
            }
            for name, call in calls.items()
        },
        "answers": answers,
        "bodies": bodies,
        "schemas": schemas,
    }


def test_the_app_can_still_read_the_api() -> None:
    saved, now = json.loads(copy.read_text(encoding="utf-8")), contract()
    assert now["answers"] == saved["answers"]
    assert now["bodies"] == saved["bodies"]
    for path, names in saved["parameters"].items():
        current = now["parameters"][path]
        assert names.items() <= current.items(), path
        # A new parameter that must be sent would refuse every installed app.
        assert not [name for name in current.keys() - names.keys() if current[name]]
    for name, schema in saved["schemas"].items():
        current = now["schemas"][name]
        for field, kind in schema["properties"].items():
            assert current["properties"].get(field) == kind, f"{name}.{field}"
        assert set(schema.get("required", [])) <= set(current.get("required", []))
    # A new field that must be sent would refuse every installed app.
    for body in saved["bodies"].values():
        name = body["$ref"].rpartition("/")[2]
        assert now["schemas"][name]["required"] == saved["schemas"][name]["required"]


if __name__ == "__main__":
    copy.parent.mkdir(parents=True, exist_ok=True)
    copy.write_text(
        json.dumps(contract(), indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
