import inspect
import sys
from collections.abc import Iterator
from typing import Any

from fastapi.routing import APIRoute

from tori import staff_ai
from tori.main import app

staff_writes_outside_admin = {
    "/api/support/hours",
    "/api/support/threads/{thread_id}/claim",
    "/api/support/threads/{thread_id}/close",
    "/api/support/threads/{thread_id}/messages",
}
# They hand staff a text to read. What staff then save goes through a recorded route.
drafts = {
    "/api/admin/products/{slug}/description-draft",
    "/api/admin/products/{slug}/review-summary",
}


def routes(items: list[Any], prefix: str = "") -> Iterator[tuple[str, APIRoute]]:
    for item in items:
        if isinstance(item, APIRoute):
            yield prefix + item.path, item
        elif router := getattr(item, "original_router", None):
            context = getattr(item, "include_context", None)
            yield from routes(router.routes, prefix + getattr(context, "prefix", ""))


def records_change(function: Any) -> bool:
    source = inspect.getsource(function)
    if "audit_change(" in source:
        return True
    # one level down, for endpoints that hand the write to a helper
    module = sys.modules[function.__module__]
    return any(
        "audit_change(" in inspect.getsource(helper)
        for name in function.__code__.co_names
        if inspect.isfunction(helper := getattr(module, name, None))
        and helper.__module__ == module.__name__
    )


def test_every_admin_write_records_a_change() -> None:
    writes = {
        path: route.endpoint
        for path, route in routes(app.routes)
        if (route.methods or set()) - {"GET", "HEAD"}
        and ("/admin/" in f"{path}/" or path in staff_writes_outside_admin)
    }
    assert len(writes) >= 30
    unrecorded = {path for path, end in writes.items() if not records_change(end)}
    assert unrecorded == drafts


def test_drafts_of_staff_change_nothing() -> None:
    source = inspect.getsource(staff_ai)
    for write in ("db.add", "db.merge", "db.delete", "insert(", "update(", "delete("):
        assert write not in source
