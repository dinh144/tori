import re
from pathlib import Path

from tori import after_sale, product_photos, return_photos


def test_every_photo_upload_passes_the_larger_limit_of_the_proxy() -> None:
    caddyfile = Path(__file__).parents[2] / "frontend" / "Caddyfile"
    block = re.search(r"@photo \{(.*?)\}", caddyfile.read_text(), re.DOTALL)
    assert block is not None
    pattern = re.search(r"path_regexp (\S+)", block[1])
    assert pattern is not None
    uploads = [
        "/api" + re.sub(r"\{\w+\}", "one", route.path)
        for module in (after_sale, product_photos, return_photos)
        for route in module.router.routes
        if "read_body" in route.endpoint.__code__.co_names
    ]
    assert len(uploads) == 3
    assert [path for path in uploads if not re.search(pattern[1], path)] == []
    # Everything else keeps the small limit.
    assert not re.search(pattern[1], "/api/trade-ins")
