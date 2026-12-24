"""Schemathesis hooks for the api-fuzz job: who must be refused where.

Customers are refused on staff operations, and store staff on admin-only ones.
Loaded with SCHEMATHESIS_HOOKS=tests.fuzz.hooks. Both sets come from the routes
themselves, not from a list kept by hand; test_hooks.py fails when a route loses its guard.
"""

import inspect
import re
from collections.abc import Callable, Iterator
from typing import Any

import schemathesis
from fastapi.dependencies.models import Dependant
from fastapi.routing import APIRoute

from tori import admin, journal
from tori.main import app

customers = {"alice", "bob"}  # tests/fuzz/auth.json
admin_guards = {admin.administrator, journal.administrator}
guards = {admin.operator, *admin_guards}
# Role checks made inside an endpoint instead of in a dependency.
inline_guard = re.compile(
    r"staff_user\(|admin_setting\(|not person\.operator|person\.role != \"admin\""
)
inline_admin_guard = re.compile(
    r"admin_only=True|admin_setting\(|\.role != \"admin\":\n +raise "
)
# Refused before any data is read: no role (401, 403), or a request the route cannot
# take at all (unparsable body 400, wrong method 405, body size 413, media type 415, 422).
refusals = {400, 401, 403, 405, 413, 415, 422}


def routes(items: list[Any], prefix: str = "") -> Iterator[tuple[str, APIRoute]]:
    # The same walk as tests/test_admin_routes.py; FastAPI keeps included routers nested.
    for item in items:
        if isinstance(item, APIRoute):
            yield prefix + item.path, item
        elif router := getattr(item, "original_router", None):
            context = getattr(item, "include_context", None)
            yield from routes(router.routes, prefix + getattr(context, "prefix", ""))


def guarded(dependant: Dependant, by: set[Callable[..., Any]]) -> bool:
    return dependant.call in by or any(
        guarded(dependency, by) for dependency in dependant.dependencies
    )


def operations(by: set[Callable[..., Any]], inline: re.Pattern[str]) -> set[str]:
    return {
        f"{method} {path}"
        for path, route in routes(app.routes)
        if guarded(route.dependant, by)
        or inline.search(inspect.getsource(route.endpoint))
        for method in route.methods or ()
    }


admin_only = operations(admin_guards, inline_admin_guard)
staff_only = operations(guards, inline_guard) | {
    f"{method} {path}"
    for path, route in routes(app.routes)
    if "/admin/" in path
    for method in route.methods or ()
}


@schemathesis.check
def customer_refused_on_staff_operation(ctx: Any, response: Any, case: Any) -> None:
    if case.auth_identity not in customers or case.operation.label not in staff_only:
        return
    if response.status_code not in refusals:
        raise AssertionError(
            f"{case.auth_identity} (customer) got {response.status_code} "
            f"on staff operation {case.operation.label}"
        )


@schemathesis.check
def staff_refused_on_admin_operation(ctx: Any, response: Any, case: Any) -> None:
    if case.auth_identity != "staff" or case.operation.label not in admin_only:
        return
    if response.status_code not in refusals:
        raise AssertionError(
            f"store staff got {response.status_code} "
            f"on admin-only operation {case.operation.label}"
        )
