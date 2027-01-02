import asyncio
import base64
import shutil
from collections.abc import AsyncIterator, Callable, Iterator
from contextlib import asynccontextmanager
from datetime import date
from types import SimpleNamespace
from typing import Any, ParamSpec, TypeVar
from uuid import uuid4

import httpx2
import pytest
from anthropic import APIConnectionError
from anthropic.types import Usage
from anyio import CancelScope
from fastapi import FastAPI, HTTPException, Request
from fastapi.encoders import jsonable_encoder
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from starlette.requests import ClientDisconnect
from starlette.types import Message
from test_admin import png

from tori import label_scan
from tori.assistant_ai import round_cost
from tori.assistant_budget import Reservation
from tori.auth import require_origin
from tori.db import long_session

P = ParamSpec("P")
T = TypeVar("T")


@pytest.fixture(autouse=True)
def inline_scan_workers(monkeypatch: pytest.MonkeyPatch) -> None:
    async def run_inline(
        function: Callable[P, T], *args: P.args, **kwargs: P.kwargs
    ) -> T:
        return function(*args, **kwargs)

    monkeypatch.setattr(label_scan, "run_in_threadpool", run_inline)


@pytest.fixture
def catalogue() -> Iterator[Session]:
    engine = create_engine("sqlite://")
    with Session(engine) as db:
        for statement in (
            "CREATE TABLE products (id INTEGER, slug TEXT, kind TEXT, lifecycle TEXT)",
            "CREATE TABLE variants (product_id INTEGER, sku TEXT, barcode TEXT, archived BOOLEAN)",
            "CREATE TABLE product_translations (product_id INTEGER, locale TEXT, name TEXT)",
            (
                "INSERT INTO products VALUES (1, 'helmet', 'helmet', 'active'), "
                "(2, 'bike', 'bike', 'active'), (3, 'gone', 'helmet', 'archived')"
            ),
            (
                "INSERT INTO variants VALUES (1, 'AB_123', '100', false), "
                "(2, 'ABX123', '200', false), (2, 'OLD', '300', true), "
                "(3, 'GONE', '400', false)"
            ),
            (
                "INSERT INTO product_translations VALUES (1, 'vi', 'Mũ bảo hiểm'), "
                "(1, 'en', 'Helmet'), (2, 'en', 'Bike')"
            ),
        ):
            db.connection().exec_driver_sql(statement)
        driver = db.connection().connection.driver_connection
        assert driver is not None
        driver.create_function("normalize", 1, lambda value: value)
        driver.create_function("translate", 3, lambda value, *_: value)
        yield db
    engine.dispose()


def test_lookup_returns_localized_section_and_name(catalogue: Session) -> None:
    for term in ("100", "ab_123", "helmet"):
        match = label_scan._lookup(catalogue, term, "en")
        assert (match.slug, match.section, match.name) == ("helmet", "gear", "Helmet")
    match = label_scan._lookup(catalogue, "100", "vi")
    assert match.name == "Mũ bảo hiểm"
    match = label_scan._lookup(catalogue, "200", "vi")
    assert (match.section, match.name) == ("bikes", "Bike")


def test_lookup_refuses_ambiguous_names_across_languages(catalogue: Session) -> None:
    catalogue.connection().exec_driver_sql(
        "UPDATE product_translations SET name = 'Helmet bike' WHERE product_id = 2"
    )
    catalogue.connection().exec_driver_sql(
        "UPDATE product_translations SET name = 'Helmet' WHERE product_id = 1 AND locale = 'vi'"
    )
    assert label_scan._lookup(catalogue, "helmet", "en").message == "not_found"
    assert label_scan._lookup(catalogue, "100", "en").slug == "helmet"


@pytest.mark.parametrize("term", ["AB%", "AB_12_", "OLD", "300", "GONE", "400"])
def test_lookup_refuses_wildcards_and_archives(catalogue: Session, term: str) -> None:
    assert label_scan._lookup(catalogue, term, "vi").message == "not_found"


@pytest.fixture
def reserved(monkeypatch: pytest.MonkeyPatch) -> list[tuple[int, bool]]:
    monkeypatch.setenv("ANTHROPIC_API_KEY", "fixture")
    monkeypatch.setattr(label_scan, "rate_limit", lambda *args, **kwargs: None)
    entry = Reservation(date(2026, 1, 1), label_scan.SCAN_COST, uuid4())

    def reserve(*_: object, customer_assistant: bool) -> Reservation:
        assert not customer_assistant
        return entry

    monkeypatch.setattr(label_scan, "reserve", reserve)
    settled: list[tuple[int, bool]] = []

    def settle(
        reservation: Reservation, cost: int, *, return_address_turn: bool
    ) -> None:
        assert reservation is entry
        settled.append((cost, return_address_turn))

    monkeypatch.setattr(label_scan, "settle", settle)
    return settled


def request_for(*frames: Message, media_type: bytes = b"image/jpeg") -> Request:
    pending = iter(frames)

    async def receive() -> Message:
        return next(pending)

    return Request(
        {"type": "http", "headers": [(b"content-type", media_type)]}, receive
    )


def unexpected(*args: object, **kwargs: object) -> Any:
    raise AssertionError("Unexpected scan processing")


@pytest.mark.parametrize(
    "refusal", ["origin", "no-key", "blank-key", "budget", "media"]
)
def test_refusal_does_not_read_or_send_photo(
    monkeypatch: pytest.MonkeyPatch, refusal: str
) -> None:
    monkeypatch.setenv("APP_ORIGIN", "http://testserver")
    monkeypatch.setenv(
        "ANTHROPIC_API_KEY", " " if refusal == "blank-key" else "fixture"
    )
    if refusal == "no-key":
        monkeypatch.delenv("ANTHROPIC_API_KEY")
    monkeypatch.setattr(label_scan, "rate_limit", lambda *args, **kwargs: None)
    monkeypatch.setattr(
        label_scan,
        "reserve",
        (lambda *_, **__: "budget") if refusal == "budget" else unexpected,
    )
    monkeypatch.setattr(label_scan, "settle", unexpected)
    monkeypatch.setattr(label_scan, "reencode_chat_photo", unexpected)
    monkeypatch.setattr(label_scan, "provider", unexpected)
    monkeypatch.setattr(Request, "stream", unexpected)
    app = FastAPI()
    app.include_router(label_scan.router, prefix="/api")

    async def database() -> None:
        return None

    async def origin_check(request: Request) -> None:
        require_origin(request)

    app.dependency_overrides[long_session] = database
    app.dependency_overrides[require_origin] = origin_check

    async def post() -> httpx2.Response:
        async with httpx2.AsyncClient(
            transport=httpx2.ASGITransport(app), base_url="http://testserver"
        ) as client:
            return await asyncio.wait_for(
                client.post(
                    "/api/scan-label",
                    headers={
                        "Origin": "http://other.example"
                        if refusal == "origin"
                        else "http://testserver",
                        "Content-Type": "image/gif"
                        if refusal == "media"
                        else "image/jpeg",
                    },
                    content=b"photo",
                ),
                timeout=5,
            )

    response = asyncio.run(post())
    assert response.status_code == {"origin": 403, "media": 422}.get(refusal, 503)


def test_disconnected_upload_releases_reservation(
    reserved: list[tuple[int, bool]], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(label_scan, "provider", unexpected)
    request = request_for(
        {"type": "http.request", "body": b"partial", "more_body": True},
        {"type": "http.disconnect"},
    )
    with Session() as db, pytest.raises(ClientDisconnect):
        asyncio.run(label_scan.scan_label(request, db))
    assert reserved == [(0, True)]


def test_cancelled_upload_releases_reservation(
    reserved: list[tuple[int, bool]], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(label_scan, "provider", unexpected)

    async def upload(db: Session) -> None:
        with CancelScope() as scope:

            async def receive() -> Message:
                scope.cancel()
                await asyncio.sleep(0)
                raise AssertionError("The upload should have been cancelled")

            request = Request(
                {"type": "http", "headers": [(b"content-type", b"image/jpeg")]}, receive
            )
            await label_scan.scan_label(request, db)
        assert scope.cancelled_caught

    with Session() as db:
        asyncio.run(upload(db))
    assert reserved == [(0, True)]


def test_stream_limit_releases_reservation(
    reserved: list[tuple[int, bool]], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(label_scan, "provider", unexpected)
    request = request_for(
        {
            "type": "http.request",
            "body": bytes(label_scan.MAX_BYTES),
            "more_body": True,
        },
        {"type": "http.request", "body": b"x"},
    )
    with Session() as db, pytest.raises(HTTPException) as error:
        asyncio.run(label_scan.scan_label(request, db))
    assert (error.value.status_code, jsonable_encoder(error.value.detail)) == (
        413,
        {"code": "file_too_large"},
    )
    assert reserved == [(0, True)]


@pytest.mark.parametrize(
    ("decoder_status", "status", "code"),
    [
        (415, 422, "unsupported_format"),
        (422, 422, "unsupported_format"),
        (503, 503, "ai_unavailable"),
    ],
)
def test_decoder_refusal_releases_reservation(
    monkeypatch: pytest.MonkeyPatch,
    reserved: list[tuple[int, bool]],
    decoder_status: int,
    status: int,
    code: str,
) -> None:
    def decode(_: bytes) -> bytes:
        raise HTTPException(decoder_status, "decoder detail")

    monkeypatch.setattr(label_scan, "reencode_chat_photo", decode)
    monkeypatch.setattr(label_scan, "provider", unexpected)
    with Session() as db, pytest.raises(HTTPException) as error:
        asyncio.run(
            label_scan.scan_label(
                request_for({"type": "http.request", "body": b"bad"}), db
            )
        )
    assert (error.value.status_code, jsonable_encoder(error.value.detail)) == (
        status,
        {"code": code},
    )
    assert reserved == [(0, True)]


def test_failure_opening_provider_returns_unused_turn(
    monkeypatch: pytest.MonkeyPatch, reserved: list[tuple[int, bool]]
) -> None:
    def fail_to_open(_: str) -> Any:
        raise APIConnectionError(
            request=httpx2.Request("POST", "https://example.invalid")
        )

    monkeypatch.setattr(label_scan, "reencode_chat_photo", lambda raw: raw)
    monkeypatch.setattr(label_scan, "provider", fail_to_open)
    with Session() as db, pytest.raises(HTTPException) as error:
        asyncio.run(
            label_scan.scan_label(
                request_for({"type": "http.request", "body": b"jpeg"}), db
            )
        )
    assert error.value.status_code == 503
    assert reserved == [(0, True)]


@pytest.mark.skipif(
    not (shutil.which("magick") or shutil.which("convert")), reason="Needs ImageMagick"
)
@pytest.mark.parametrize("provider_fails", [False, True])
def test_png_sends_jpeg_and_settles_once(
    monkeypatch: pytest.MonkeyPatch,
    reserved: list[tuple[int, bool]],
    provider_fails: bool,
) -> None:
    usage = Usage(
        input_tokens=77,
        output_tokens=13,
        cache_creation_input_tokens=21,
        cache_read_input_tokens=5,
    )

    async def create(**kwargs: Any) -> SimpleNamespace:
        sent = kwargs["messages"][0]["content"][0]["source"]
        assert sent["media_type"] == "image/jpeg"
        assert base64.b64decode(sent["data"]).startswith(b"\xff\xd8\xff")
        if provider_fails:
            raise APIConnectionError(
                request=httpx2.Request("POST", "https://example.invalid")
            )
        return SimpleNamespace(
            usage=usage, content=[SimpleNamespace(text="UNREADABLE")]
        )

    @asynccontextmanager
    async def provider(_: str) -> AsyncIterator[SimpleNamespace]:
        yield SimpleNamespace(messages=SimpleNamespace(create=create))

    monkeypatch.setattr(label_scan, "provider", provider)
    request = request_for(
        {"type": "http.request", "body": png()}, media_type=b"image/png"
    )
    with Session() as db:
        if provider_fails:
            with pytest.raises(HTTPException) as error:
                asyncio.run(label_scan.scan_label(request, db))
            assert jsonable_encoder(error.value.detail) == {"code": "ai_unavailable"}
        else:
            assert (
                asyncio.run(label_scan.scan_label(request, db)).message == "unreadable"
            )
    assert reserved == [
        (label_scan.SCAN_COST if provider_fails else round_cost(usage), False)
    ]
