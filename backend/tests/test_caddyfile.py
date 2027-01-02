import re
from pathlib import Path

from fastapi.routing import APIRoute

from tori import after_sale, launch, product_photos, return_photos, reviews, support
from tori.label_scan import MAX_BYTES


def test_label_scan_has_its_own_upload_limit() -> None:
    text = (Path(__file__).parents[2] / "frontend" / "Caddyfile").read_text()
    scan = re.search(
        r"handle /api/scan-label \{\s+request_body \{\s+max_size (\d+)\s+\}"
        r"\s+reverse_proxy api:8000\s+\}",
        text,
    )
    assert scan is not None
    assert int(scan[1]) == MAX_BYTES + 1024
    assert scan.start() < text.index("handle @api")


def test_every_photo_upload_passes_the_larger_limit_of_the_proxy() -> None:
    caddyfile = Path(__file__).parents[2] / "frontend" / "Caddyfile"
    text = caddyfile.read_text()
    matchers = [
        (method, pattern)
        for name, method, pattern in re.findall(
            r"@(\w+) \{\s+method (\w+)\s+path_regexp (\S+)\s+\}", text
        )
        if re.search(rf"handle @{name} \{{\s+request_body \{{\s+max_size 9MB\s", text)
    ]

    def large(method: str, path: str) -> bool:
        return any(
            method == allowed and re.search(pattern, path)
            for allowed, pattern in matchers
        )

    uploads = [
        (method, "/api" + re.sub(r"\{\w+\}", "one", route.path))
        for router in (
            after_sale.router,
            launch.admin,
            product_photos.router,
            return_photos.router,
            reviews.router,
            support.router,
        )
        for route in router.routes
        if isinstance(route, APIRoute)
        and "read_body" in route.endpoint.__code__.co_names
        for method in route.methods or ()
    ]
    assert len(uploads) == 6
    assert [upload for upload in uploads if not large(*upload)] == []
    # Everything else keeps the small limit.
    assert not large("POST", "/api/trade-ins")
    assert not large("PUT", "/api/admin/launch/items/one")
    assert not large("POST", "/api/admin/launch/items/one/photo")


def test_what_installs_the_apps_is_not_cached_for_a_day() -> None:
    frontend = Path(__file__).parents[2] / "frontend"
    block = re.search(
        r"@static \{(.*?)\}", (frontend / "Caddyfile").read_text(), re.DOTALL
    )
    assert block is not None
    workers = [
        f"/{path.name}" for path in sorted((frontend / "public").glob("*-sw.js"))
    ]
    assert len(workers) == 2
    assert [path for path in [*workers, "*.webmanifest"] if path not in block[1]] == []


def test_every_page_of_the_shop_is_known_to_the_server() -> None:
    frontend = Path(__file__).parents[2] / "frontend"
    unknown = re.search(
        r"@unknown \{\s+not path_regexp (\S+)", (frontend / "Caddyfile").read_text()
    )
    assert unknown is not None
    main = (frontend / "src" / "main.tsx").read_text()
    gear = re.search(
        r"gearEntries = \[(.*?)\n\]",
        (frontend / "src" / "shop-menu.tsx").read_text(),
        re.DOTALL,
    )
    assert gear is not None
    routes = [
        *re.findall(r'<Route\b[^>]*?\spath="([^"]+)"', main),
        *re.findall(r'useMatch\("([^"]+)"\)', main),
        *re.findall(r'^\s*\["([^"]+)"', gear[1], re.MULTILINE),
    ]
    # Every route is read: the two without a literal path are the home page and the gear lists.
    assert (
        len(re.findall(r"<Route\b", main))
        == len(re.findall(r'<Route\b[^>]*?\spath="', main)) + 2
    )
    pages = [
        "/" + re.sub(r":\w+", "one", route).replace("*", "one/two").lstrip("/")
        for route in routes
        if route != "*"
    ]
    assert [page for page in ["/", *pages] if not re.search(unknown[1], page)] == []
    for page in ("/nope", "/bikes-old", "/stores/one", "/orders/one/two", "/me"):
        assert not re.search(unknown[1], page)
