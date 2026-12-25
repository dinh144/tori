"""What a link shows in a chat or on a social network, which run no scripts."""

import os
import shutil
import subprocess
import sys
import time
from base64 import b64decode, b64encode
from collections.abc import Callable, Iterator
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Thread
from urllib.parse import quote, unquote
from uuid import uuid4

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from tori.db import database_engine
from tori.demo import seed_demo
from tori.main import app
from tori.models import Product, ProductTranslation

frontend = Path(__file__).parents[2] / "frontend"
bike = "giant-escape-disc-2"


@pytest.mark.skipif(
    "TORI_TEST_DATABASE_URL" not in os.environ,
    reason="Set TORI_TEST_DATABASE_URL to a migrated disposable PostgreSQL database",
)
def test_a_product_names_itself_in_a_link_preview(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("DATABASE_URL", os.environ["TORI_TEST_DATABASE_URL"])
    monkeypatch.setenv("APP_ORIGIN", "https://tori.test/")
    with Session(database_engine()) as db:
        seed_demo(db)
        db.commit()
        name = db.scalar(
            select(ProductTranslation.name)
            .join(Product)
            .where(Product.slug == bike, ProductTranslation.locale == "vi")
        )
    client = TestClient(app)

    def tags(path: str) -> str:
        response = client.get(f"/api/share/{path}")
        assert response.status_code == 204, response.text
        return b64decode(response.headers["X-Share"]).decode()

    found = tags(f"bikes/{bike}")
    assert f"<title>{name} | Tori</title>" in found
    assert f'property="og:url" content="https://tori.test/bikes/{bike}"' in found
    image = found.split('property="og:image" content="https://tori.test')[1]
    assert (frontend / "public").joinpath(image.split('"')[0].lstrip("/")).is_file()
    assert "Đồ án môn học" in found
    # A product answers under both addresses only where the shop shows it.
    assert "/gear/fizik-kudo-mips" in tags("gear/fizik-kudo-mips")
    for missing in ("bikes/fizik-kudo-mips", "bikes/nothing", "gear/nothing"):
        assert client.get(f"/api/share/{missing}").status_code == 404

    with Session(database_engine()) as db:
        vietnamese = (
            select(Product.id).where(Product.slug == bike).scalar_subquery()
            == ProductTranslation.product_id
        ) & (ProductTranslation.locale == "vi")
        before = db.scalar(select(ProductTranslation.name).where(vietnamese))
        try:
            db.execute(
                update(ProductTranslation)
                .where(vietnamese)
                .values(name='"><script>{{env "X"}}')
            )
            db.commit()
            assert "<script>" not in tags(f"bikes/{bike}")
        finally:
            db.execute(update(ProductTranslation).where(vietnamese).values(name=before))
            db.commit()

        named = update(Product).where(Product.slug == bike)
        odd = 'a"><b>&'
        try:
            db.execute(named.values(slug=odd))
            db.commit()
            address = "https://tori.test/bikes/a&quot;&gt;&lt;b&gt;&amp;"
            assert f'property="og:url" content="{address}"' in tags(
                f"bikes/{quote(odd)}"
            )
        finally:
            db.execute(update(Product).where(Product.slug == odd).values(slug=bike))
            db.commit()


@pytest.fixture
def web(tmp_path: Path) -> Iterator[tuple[str, Callable[[], None]]]:
    """The real Caddy with the real page, before an API that knows one bike."""
    if sys.platform != "linux" or shutil.which("docker") is None:
        pytest.skip("Needs Docker on Linux")

    class Api(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            path = unquote(self.path)
            if path == "/api/share/bikes/one":
                self.send_response(204)
                tags = '<title>Xe một | Tori</title>{{env "PATH"}}'
                self.send_header("X-Share", b64encode(tags.encode()).decode())
            else:
                self.send_response(500 if path.endswith("/broken") else 404)
            self.end_headers()

        def log_message(self, format: str, *args: object) -> None:
            pass

    api = ThreadingHTTPServer(("127.0.0.1", 0), Api)
    Thread(target=api.serve_forever).start()
    stopped = False

    def stop() -> None:
        nonlocal stopped
        if not stopped:
            api.shutdown()
            api.server_close()
        stopped = True

    with ThreadingHTTPServer(("127.0.0.1", 0), Api) as probe:
        port = probe.server_port
    config = (frontend / "Caddyfile").read_text()
    config = config.replace("api:8000", f"127.0.0.1:{api.server_port}")
    config = config.replace("127.0.0.1:8080", f"127.0.0.1:{port}")
    # No second site, no admin port: only the local one is asked here.
    config = config.replace("{$TORI_SITE} {\n\timport tori\n}\n", "")
    config = config.replace("{\n", "{\n\tadmin off\n", 1)
    (tmp_path / "Caddyfile").write_text(config)
    shutil.copy(frontend / "index.html", tmp_path)
    image = (frontend / "Dockerfile").read_text().split("\nFROM ")[-1].split()[0]
    name = f"tori-share-{uuid4().hex}"
    files = ("Caddyfile:/etc/caddy/Caddyfile:ro", "index.html:/srv/index.html:ro")
    volumes = [f"--volume={tmp_path}/{file}" for file in files]
    command = ["docker", "run", "--rm", "--detach", "--network=host", "--name", name]
    subprocess.run([*command, *volumes, image], check=True, capture_output=True)
    try:
        for _ in range(100):
            try:
                httpx.get(f"http://127.0.0.1:{port}/")
                break
            except httpx.TransportError:
                time.sleep(0.1)
        yield f"http://127.0.0.1:{port}", stop
    finally:
        subprocess.run(["docker", "stop", name], check=False, capture_output=True)
        stop()


def test_caddy_puts_the_preview_in_the_page(
    web: tuple[str, Callable[[], None]],
) -> None:
    address, stop_api = web
    app_root = '<div id="root">'

    def get(path: str) -> httpx.Response:
        return httpx.get(f"{address}{path}")

    one = get("/bikes/one?sku=A")
    assert one.status_code == 200 and app_root in one.text
    assert one.text.count("<title>") == 1
    # Text of the API is text: Caddy runs nothing in it.
    assert '<title>Xe một | Tori</title>{{env "PATH"}}' in one.text
    assert one.text.count('property="og:title"') == 0
    assert "Etag" not in one.headers
    assert one.headers["Cache-Control"] == "no-cache"
    assert one.headers["X-Robots-Tag"] == "noindex, nofollow"

    # The app itself says that there is no such bike.
    for missing in ("/bikes/none", "/gear/none", "/bikes/xe-%C4%91%E1%BA%A1p"):
        page = get(missing)
        assert page.status_code == 404 and app_root in page.text
        assert "<title>Tori</title>" in page.text
    for path in ("/", "/bikes", "/bikes/broken"):
        page = get(path)
        assert page.status_code == 200 and app_root in page.text
        assert "<title>Tori</title>" in page.text
    # There is no site map, and a page in its place would be a wrong answer.
    for path in ("/robots.txt", "/sitemap.xml"):
        assert get(path).status_code == 404

    stop_api()
    page = get("/bikes/one")
    assert page.status_code == 200 and "<title>Tori</title>" in page.text
    assert get("/api/health").status_code == 502
