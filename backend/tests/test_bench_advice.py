import asyncio
import json
import os
from collections.abc import AsyncIterator, Callable, Iterator
from datetime import date
from threading import Event
from typing import Any
from uuid import UUID

import pytest
import test_checkout
from fake_claude import Server, sse
from fastapi.testclient import TestClient
from httpx2 import ASGITransport, AsyncByteStream, AsyncClient, Request, Response
from sqlalchemy import delete, select, update
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session
from test_checkout import headers, origin

from tori import assistant_ai, bench_advice
from tori.assistant_budget import Reservation
from tori.bench_advice import (
    BuildItemFact,
    BuildSummary,
    FitStatus,
    fallback_explanation,
)
from tori.db import database_engine
from tori.demo import seed_demo
from tori.hardware_fit import Decision
from tori.main import app
from tori.models import (
    AssistantAddressKey,
    AssistantDailySpend,
    AssistantSetting,
    AssistantTurn,
    LoginLimit,
    Variant,
)

requires_db = pytest.mark.skipif(
    "TORI_TEST_DATABASE_URL" not in os.environ,
    reason="Set TORI_TEST_DATABASE_URL to a migrated disposable PostgreSQL database",
)


def make_summary(
    *,
    bike_name: str = "Trek FX 2 Gen 4",
    bike_price_vnd: int | None = 19_900_000,
    bike_price_varies: bool = False,
    bike_weight_grams: int | None = 11_810,
    bike_weight_note: str | None = None,
    total_price_vnd: int | None = 20_700_000,
    total_weight_grams: int | None = 12_490,
    known_weight_grams: int | None = None,
    weight_approximate: bool = True,
    missing_price_items: list[str] | None = None,
    missing_weight_items: list[str] | None = None,
    fit_status: FitStatus = "check_at_store",
    items: list[BuildItemFact] | None = None,
) -> BuildSummary:
    default_items = [
        BuildItemFact(
            slug="jett-alloy-rear-rack",
            name="Jett Alloy Rear Rack",
            price_vnd=800_000,
            weight_grams=680,
            weight_note=None,
            in_stock=True,
            fit=Decision(
                result="fits_by_specification",
                reason="specifications_match",
                host_spec="rack & mudguard mounts",
                attachment_spec="rack_standard: 26-29",
            ),
        )
    ]
    return BuildSummary(
        bike_slug="trek-fx-2-gen-4",
        bike_name=bike_name,
        bike_price_vnd=bike_price_vnd,
        bike_price_varies=bike_price_varies,
        bike_weight_grams=bike_weight_grams,
        bike_weight_note=bike_weight_note,
        total_price_vnd=total_price_vnd,
        total_weight_grams=total_weight_grams,
        known_weight_grams=known_weight_grams,
        weight_approximate=weight_approximate,
        missing_price_items=missing_price_items or [],
        missing_weight_items=missing_weight_items or [],
        fit_status=fit_status,
        items=default_items if items is None else items,
    )


def test_fallback_explanation_exact_and_approximate_weights_in_vi_and_en() -> None:
    approx = make_summary()
    vi_approx = fallback_explanation(approx, "vi")
    en_approx = fallback_explanation(approx, "en")
    assert "20.700.000 ₫" in vi_approx
    assert "12,49 kg" in vi_approx
    assert "tham khảo" in vi_approx
    assert "20,700,000 VND" in en_approx
    assert "12.49 kg" in en_approx
    assert "reference" in en_approx
    grams = make_summary(total_weight_grams=12_037, weight_approximate=False)
    assert "12,037 kg" in fallback_explanation(grams, "vi")
    assert "12.037 kg" in fallback_explanation(grams, "en")

    exact = make_summary(
        bike_weight_note=None,
        weight_approximate=False,
        bike_price_varies=True,
        fit_status="fits",
        items=[
            BuildItemFact(
                slug="topeak-cagemount",
                name="Topeak CageMount",
                price_vnd=250_000,
                weight_grams=45,
                weight_note=None,
                in_stock=True,
                fit=Decision(
                    result="fits", reason="interface_and_installation_verified"
                ),
            )
        ],
    )
    vi_exact = fallback_explanation(exact, "vi")
    en_exact = fallback_explanation(exact, "en")
    assert "từ 20.700.000 ₫" in vi_exact.lower()
    assert "12,49 kg" in vi_exact
    assert "vừa với xe" in vi_exact
    assert "from 20,700,000 VND" in en_exact
    assert "all 1 selected item(s) fit" in en_exact


def test_fallback_explanation_missing_weight_missing_price_and_fit_statuses() -> None:
    missing = make_summary(
        bike_name="Brompton C Line 4-speed",
        bike_price_vnd=None,
        total_price_vnd=None,
        bike_weight_grams=None,
        bike_weight_note="from 11.3 kg",
        total_weight_grams=None,
        known_weight_grams=680,
        weight_approximate=False,
        missing_price_items=["Brompton C Line 4-speed"],
        missing_weight_items=["Brompton C Line 4-speed"],
        fit_status="incompatible",
        items=[
            BuildItemFact(
                slug="jett-triple-compound-72mm-brake-pads",
                name="Jett Triple Compound 72 mm Rim Brake Pads",
                price_vnd=120_000,
                weight_grams=None,
                weight_note=None,
                in_stock=True,
                fit=Decision(result="does_not_fit", reason="brake_system_mismatch"),
            ),
            BuildItemFact(
                slug="giant-recon-tl-100",
                name="Giant Recon TL 100",
                price_vnd=600_000,
                weight_grams=33,
                weight_note=None,
                in_stock=True,
                fit=Decision(result="unknown", reason="host_specification_missing"),
            ),
        ],
    )
    vi_text = fallback_explanation(missing, "vi")
    en_text = fallback_explanation(missing, "en")
    assert "Tổng giá chưa biết" in vi_text
    assert "Tổng cân nặng chưa biết" in vi_text
    assert "từ 11,3 kg" in vi_text
    assert "from 11.3 kg" not in vi_text
    assert "680 g" in vi_text
    assert "không vừa ở Jett Triple Compound 72 mm Rim Brake Pads" in vi_text
    assert "chưa rõ độ vừa ở Giant Recon TL 100" in vi_text

    assert "Total price is unknown" in en_text
    assert "Total weight is unknown" in en_text
    assert "from 11.3 kg" in en_text
    assert "does not fit: Jett Triple Compound 72 mm Rim Brake Pads" in en_text
    assert "unknown fit: Giant Recon TL 100" in en_text

    ranged = make_summary(
        bike_weight_grams=None,
        bike_weight_note="11.2–11.8 kg",
        total_weight_grams=None,
        weight_approximate=False,
        missing_weight_items=["Trek FX 2 Gen 4"],
    )
    vi_range = fallback_explanation(ranged, "vi")
    en_range = fallback_explanation(ranged, "en")
    assert "11,2–11,8 kg" in vi_range
    assert "11.2–11.8 kg" in en_range

    no_items = make_summary(
        total_price_vnd=19_900_000,
        total_weight_grams=11_810,
        fit_status="no_items",
        items=[],
    )
    assert "Chưa có phụ kiện" in fallback_explanation(no_items, "vi")
    assert "No accessories are selected yet" in fallback_explanation(no_items, "en")

    unknown_only = make_summary(
        fit_status="unknown",
        items=[
            BuildItemFact(
                slug="giant-recon-tl-100",
                name="Giant Recon TL 100",
                price_vnd=600_000,
                weight_grams=33,
                weight_note=None,
                in_stock=True,
                fit=Decision(result="unknown", reason="host_specification_missing"),
            )
        ],
    )
    assert "chưa rõ độ vừa ở Giant Recon TL 100" in fallback_explanation(
        unknown_only, "vi"
    )
    assert "unknown fit: Giant Recon TL 100" in fallback_explanation(unknown_only, "en")


def test_fallback_explanation_model_figure_bike_with_missing_accessory_weight() -> None:
    partial = make_summary(
        bike_weight_grams=11_810,
        bike_weight_note=None,
        weight_approximate=True,
        total_weight_grams=None,
        known_weight_grams=11_810,
        missing_weight_items=["Giant Escape Fender Set"],
    )
    vi_text = fallback_explanation(partial, "vi")
    en_text = fallback_explanation(partial, "en")
    assert "model_figure" not in vi_text
    assert "model_figure" not in en_text
    assert "11,81 kg" in vi_text
    assert "11.81 kg" in en_text


@pytest.fixture
def bench_client(monkeypatch: pytest.MonkeyPatch) -> Iterator[TestClient]:
    if "TORI_TEST_DATABASE_URL" not in os.environ:
        pytest.skip(
            "Set TORI_TEST_DATABASE_URL to a migrated disposable PostgreSQL database"
        )
    monkeypatch.setenv("DATABASE_URL", os.environ["TORI_TEST_DATABASE_URL"])
    monkeypatch.setenv("APP_ORIGIN", origin)
    with Session(database_engine()) as db, db.begin():
        test_checkout.park_earlier_work(db)
        seed_demo(db)
        for table in (LoginLimit, AssistantAddressKey, AssistantTurn):
            db.execute(delete(table))
        db.execute(update(AssistantDailySpend).values(nanodollars=0))
    yield TestClient(app)
    with Session(database_engine()) as db, db.begin():
        db.execute(delete(AssistantTurn))
        db.execute(update(AssistantDailySpend).values(nanodollars=0))


def use(monkeypatch: pytest.MonkeyPatch, server: Server) -> Server:
    monkeypatch.setenv("ANTHROPIC_API_KEY", "mock-key")
    monkeypatch.setattr(assistant_ai, "provider", server.connect)
    return server


@pytest.fixture
def stub_budget(monkeypatch: pytest.MonkeyPatch) -> None:
    async def inline(function: Callable[..., Any], *args: object) -> Any:
        return function(*args)

    monkeypatch.setattr(bench_advice, "run_in_threadpool", inline)
    monkeypatch.setattr(bench_advice, "settle", lambda *_: None)
    monkeypatch.setattr(bench_advice, "record", lambda _: None)


@pytest.mark.usefixtures("stub_budget")
@pytest.mark.parametrize(
    ("locale", "tip"),
    [
        ("en", "A rear rack is useful for carrying a bag on the ride to work."),
        ("vi", "Baga sau tiện để chở túi đồ khi đạp xe đi làm."),
    ],
)
def test_explain_build_uses_shop_tip_and_sends_only_eligible_uses(
    monkeypatch: pytest.MonkeyPatch, locale: str, tip: str
) -> None:
    server = use(monkeypatch, Server([["rack"]]))
    monkeypatch.setattr(
        bench_advice,
        "reserve",
        lambda _principal, _address, maximum: Reservation(
            date.today(), maximum, UUID(int=0)
        ),
    )
    summary = make_summary(bike_name="Private bike name")
    summary.items[0].name = "Private item name"
    visit = bench_advice.Visit(
        None,
        "127.0.0.1",
        "vi" if locale == "vi" else "en",
        summary,
        {"jett-alloy-rear-rack": "rack"},
    )
    response = asyncio.run(bench_advice.explain_build(visit))
    assert response.text == fallback_explanation(summary, visit.locale)
    assert response.tip == tip
    assert response.source == "model"
    assert response.answered is True
    assert len(server.requests) == 1
    sent = json.loads(server.requests[0]["messages"][0]["content"])
    assert sent == {
        "rack": "A rear rack is useful for carrying a bag on the ride to work."
    }


@pytest.mark.usefixtures("stub_budget")
@pytest.mark.parametrize(
    ("locale", "candidate"),
    [
        ("en", "This rack bolts straight onto your frame and prevents collisions."),
        ("en", "lamp"),
        ("en", "rack and lamp"),
        ("en", "Great rack for the price on daily commutes."),
        ("en", "This rear rack fits your bike for daily commutes."),
        ("en", "Baga sau giúp bạn chở đồ đi làm hằng ngày."),
        ("vi", "A rear rack helps carry bags on daily commutes."),
        ("en", "A rear rack helps carry bags. It is great for errands."),
        ("en", "Call example@tori.vn for riding tips."),
    ],
)
def test_explain_build_refuses_disallowed_tip_and_keeps_shop_summary(
    monkeypatch: pytest.MonkeyPatch, locale: str, candidate: str
) -> None:
    server = use(monkeypatch, Server([[candidate]]))
    monkeypatch.setattr(
        bench_advice,
        "reserve",
        lambda _principal, _address, maximum: Reservation(
            date.today(), maximum, UUID(int=0)
        ),
    )
    summary = make_summary()
    visit = bench_advice.Visit(
        None,
        "127.0.0.1",
        "vi" if locale == "vi" else "en",
        summary,
        {"jett-alloy-rear-rack": "rack"},
    )
    response = asyncio.run(bench_advice.explain_build(visit))
    assert len(server.requests) == 1
    assert response.text == fallback_explanation(summary, visit.locale)
    assert response.tip is None
    assert response.source == "fallback"
    assert response.answered is False


@pytest.mark.usefixtures("stub_budget")
def test_explain_build_skips_model_without_accessories(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def unexpected(*_: object) -> None:
        pytest.fail("No accessories chosen must not reserve budget or call provider")

    server = use(monkeypatch, Server([]))
    monkeypatch.setattr(bench_advice, "reserve", unexpected)
    summary = make_summary(fit_status="no_items", items=[])
    visit = bench_advice.Visit(None, "127.0.0.1", "en", summary)
    response = asyncio.run(bench_advice.explain_build(visit))
    assert response.text == fallback_explanation(summary, "en")
    assert response.tip is None
    assert response.source == "fallback"
    assert response.answered is False
    assert not server.requests


@pytest.mark.usefixtures("stub_budget")
def test_explain_build_falls_back_on_provider_failure(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    use(monkeypatch, Server([["ok"]], status=529))
    monkeypatch.setattr(
        bench_advice,
        "reserve",
        lambda _principal, _address, maximum: Reservation(
            date.today(), maximum, UUID(int=0)
        ),
    )
    summary = make_summary()
    visit = bench_advice.Visit(
        None, "127.0.0.1", "en", summary, {"jett-alloy-rear-rack": "rack"}
    )
    response = asyncio.run(bench_advice.explain_build(visit))
    assert response.text == fallback_explanation(summary, "en")
    assert response.tip is None
    assert response.source == "fallback"
    assert response.answered is False


@pytest.mark.usefixtures("stub_budget")
@pytest.mark.parametrize("cancel", [False, True], ids=["read-error", "cancelled"])
def test_interrupted_stream_settles_and_records(
    monkeypatch: pytest.MonkeyPatch, cancel: bool
) -> None:
    async def run() -> None:
        started = asyncio.Event()

        class InterruptedStream(AsyncByteStream):
            async def __aiter__(self) -> AsyncIterator[bytes]:
                yield b": stream open\n\n"
                started.set()
                if cancel:
                    await asyncio.Future()
                raise OSError("broken response body")

        class InterruptedServer(Server):
            async def handle(self, request: Request) -> Response:
                return Response(
                    200,
                    headers={"content-type": "text/event-stream"},
                    stream=InterruptedStream(),
                )

        use(monkeypatch, InterruptedServer([]))
        maximum = assistant_ai.MAX_ROUND_COST
        reservation = Reservation(date.today(), maximum, UUID(int=0))
        settlements: list[tuple[Reservation, int]] = []
        turns: list[AssistantTurn] = []
        monkeypatch.setattr(bench_advice, "reserve", lambda *_: reservation)
        monkeypatch.setattr(
            bench_advice,
            "settle",
            lambda entry, cost: settlements.append((entry, cost)),
        )
        monkeypatch.setattr(bench_advice, "record", turns.append)
        summary = make_summary()
        visit = bench_advice.Visit(
            None, "127.0.0.1", "en", summary, {"jett-alloy-rear-rack": "rack"}
        )

        task = asyncio.create_task(bench_advice.explain_build(visit))
        await asyncio.wait_for(started.wait(), timeout=1)
        if cancel:
            task.cancel()
            with pytest.raises(asyncio.CancelledError):
                await task
        else:
            response = await task
            assert response.text == fallback_explanation(summary, "en")
            assert response.tip is None
            assert response.source == "fallback"

        assert settlements == [(reservation, maximum)]
        assert [(turn.mode, turn.reason, turn.nanodollars) for turn in turns] == [
            (
                "stopped" if cancel else "fallback",
                "cancelled" if cancel else "unavailable",
                maximum,
            )
        ]

    asyncio.run(run())


@pytest.mark.usefixtures("stub_budget")
@pytest.mark.parametrize("complete", [False, True], ids=["clean-eof", "final-usage"])
def test_stream_only_refunds_budget_with_final_usage(
    monkeypatch: pytest.MonkeyPatch, complete: bool
) -> None:
    class UsageServer(Server):
        async def handle(self, request: Request) -> Response:
            body = sse(["rack"])
            return Response(
                200,
                headers={"content-type": "text/event-stream"},
                text=body if complete else body.split("event: message_delta", 1)[0],
            )

    use(monkeypatch, UsageServer([]))
    maximum = assistant_ai.MAX_ROUND_COST
    reservation = Reservation(date.today(), maximum, UUID(int=0))
    charges: list[int] = []
    turns: list[AssistantTurn] = []
    monkeypatch.setattr(bench_advice, "reserve", lambda *_: reservation)
    monkeypatch.setattr(bench_advice, "settle", lambda _, cost: charges.append(cost))
    monkeypatch.setattr(bench_advice, "record", turns.append)
    visit = bench_advice.Visit(
        None, "127.0.0.1", "en", make_summary(), {"jett-alloy-rear-rack": "rack"}
    )

    response = asyncio.run(bench_advice.explain_build(visit))

    assert response.answered is complete
    assert charges == [250_000 if complete else maximum]
    assert [turn.nanodollars for turn in turns] == charges


@pytest.mark.parametrize("admitted", [True, False], ids=["reserved", "budget-refused"])
def test_direct_cancellation_during_reservation_waits_for_worker(
    monkeypatch: pytest.MonkeyPatch, admitted: bool
) -> None:
    async def run() -> None:
        loop = asyncio.get_running_loop()
        started = asyncio.Event()
        release = Event()
        maximum = assistant_ai.MAX_ROUND_COST
        reservation = Reservation(date.today(), maximum, UUID(int=0))
        settlements: list[tuple[Reservation, int]] = []
        turns: list[AssistantTurn] = []

        def reserve(*_: object) -> Reservation | str:
            loop.call_soon_threadsafe(started.set)
            assert release.wait(timeout=5)
            return reservation if admitted else "budget"

        server = use(monkeypatch, Server([["rack"]]))
        monkeypatch.setattr(bench_advice, "reserve", reserve)
        monkeypatch.setattr(
            bench_advice,
            "settle",
            lambda entry, cost: settlements.append((entry, cost)),
        )
        monkeypatch.setattr(bench_advice, "record", turns.append)
        visit = bench_advice.Visit(
            None, "127.0.0.1", "en", make_summary(), {"jett-alloy-rear-rack": "rack"}
        )
        task = asyncio.create_task(bench_advice.explain_build(visit))
        try:
            await asyncio.wait_for(started.wait(), timeout=2)
            task.cancel()
            await asyncio.sleep(0)
        finally:
            release.set()
        with pytest.raises(asyncio.CancelledError):
            await asyncio.wait_for(task, timeout=2)

        assert not server.requests
        assert settlements == ([(reservation, maximum)] if admitted else [])
        assert [(turn.mode, turn.reason, turn.nanodollars) for turn in turns] == [
            ("stopped", "cancelled", maximum if admitted else 0)
        ]

    asyncio.run(run())


def test_oversized_body_is_rejected_before_loading_the_bench(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def unexpected() -> None:
        pytest.fail("Oversized input must not load the bench")

    monkeypatch.setitem(app.dependency_overrides, bench_advice.start_visit, unexpected)

    async def request() -> Response:
        async with AsyncClient(
            transport=ASGITransport(app=app), base_url="http://testserver"
        ) as client:
            return await client.post(
                "/api/bench/trek-fx-2-gen-4/explanation",
                headers={**headers, "Content-Type": "application/json"},
                content=b'{"items":[]}' + b" " * (32 * 1024),
            )

    response = asyncio.run(request())
    assert response.status_code == 413


def explain(
    client: TestClient,
    slug: str = "trek-fx-2-gen-4",
    items: list[str] | None = None,
    locale: str = "vi",
) -> Response:
    selections = []
    if items:
        bench = client.get(f"/api/bench/{slug}?locale={locale}").json()
        skus = {item["slug"]: item["sku"] for item in bench}
        selections = [{"slug": item, "sku": skus.get(item)} for item in items]
    return client.post(
        f"/api/bench/{slug}/explanation",
        headers=headers,
        json={"items": selections, "locale": locale},
    )


def last_turn() -> tuple[str, str | None, int]:
    with Session(database_engine()) as db:
        turn = db.scalars(
            select(AssistantTurn).order_by(AssistantTurn.at.desc())
        ).first()
        assert turn is not None and turn.tools == ["explain_build"]
        return turn.mode, turn.reason, turn.nanodollars


def spent() -> int:
    with Session(database_engine()) as db:
        return sum(db.scalars(select(AssistantDailySpend.nanodollars)))


@requires_db
def test_known_build_uses_model_and_records_budget(
    bench_client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    probe = explain(bench_client, "trek-fx-2-gen-4", ["jett-alloy-rear-rack"])
    assert probe.status_code == 200, probe.text
    summary = probe.json()["summary"]
    assert summary["total_weight_grams"] == 12_490
    assert summary["weight_approximate"] is True
    assert summary["bike_weight_note"] is None
    assert summary["fit_status"] == "check_at_store"
    assert (
        summary["total_price_vnd"]
        == summary["bike_price_vnd"] + summary["items"][0]["price_vnd"]
    )
    tip = "Baga sau tiện để chở túi đồ khi đạp xe đi làm."
    server = use(monkeypatch, Server([["rack"]]))
    no_items = explain(bench_client, "trek-fx-2-gen-4")
    assert no_items.status_code == 200, no_items.text
    assert no_items.json()["source"] == "fallback"
    assert no_items.json()["tip"] is None
    assert not server.requests

    response = explain(bench_client, "trek-fx-2-gen-4", ["jett-alloy-rear-rack"])
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["source"] == "model"
    assert body["answered"] is True
    assert body["tip"] == tip
    assert "12,49 kg" in body["text"]
    assert body["summary"]["total_weight_grams"] == 12_490
    assert response.headers["cache-control"] == "no-store"
    assert "set-cookie" not in response.headers
    assert len(server.requests) == 1
    assert json.loads(server.requests[0]["messages"][0]["content"]) == {
        "rack": "A rear rack is useful for carrying a bag on the ride to work.",
    }
    assert last_turn()[0] == "model"
    assert 0 < spent() < assistant_ai.MAX_ROUND_COST


@requires_db
def test_missing_and_unresolved_weights_report_unknown(
    bench_client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    escape = explain(
        bench_client, "giant-escape-disc-2", ["giant-escape-fender-set"], "vi"
    )
    assert escape.status_code == 200, escape.text
    escape_body = escape.json()
    assert escape_body["source"] == "fallback"
    assert escape_body["answered"] is False
    assert escape_body["summary"]["total_weight_grams"] is None
    assert "Giant Escape Disc 2" in escape_body["summary"]["missing_weight_items"]
    assert "Giant Escape Fender Set" in escape_body["summary"]["missing_weight_items"]
    assert "chưa biết" in escape_body["text"].lower()

    brompton = explain(bench_client, "brompton-c-line-4-speed", [], "en")
    assert brompton.status_code == 200, brompton.text
    brompton_body = brompton.json()
    assert brompton_body["summary"]["bike_weight_grams"] is None
    assert brompton_body["summary"]["total_weight_grams"] is None
    assert brompton_body["summary"]["bike_weight_note"] == "from 11.3 kg"
    assert "unknown" in brompton_body["text"].lower()


@requires_db
def test_unpriced_item_has_stock_but_no_total_price(
    bench_client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    with Session(database_engine()) as db, db.begin():
        variant = db.scalars(
            select(Variant).where(Variant.sku == "TORI-TOPEAK-CAGEMOUNT-1")
        ).one()
        variant_id, restored_price = variant.id, variant.price_vnd
        variant.price_vnd = None
    try:
        for locale, unknown in (
            ("en", "Total price is unknown"),
            ("vi", "Tổng giá chưa biết"),
        ):
            response = explain(
                bench_client, "giant-escape-disc-2", ["topeak-cagemount"], locale
            )
            assert response.status_code == 200, response.text
            body = response.json()
            summary = body["summary"]
            [item] = summary["items"]
            assert item["price_vnd"] is None
            assert item["in_stock"] is True
            assert summary["total_price_vnd"] is None
            assert summary["missing_price_items"] == [item["name"]]
            assert unknown in body["text"]
            assert item["weight_grams"] == 45
            assert item["name"] not in summary["missing_weight_items"]
            assert summary["known_weight_grams"] == 45
    finally:
        with Session(database_engine()) as db, db.begin():
            db.execute(
                update(Variant)
                .where(Variant.id == variant_id)
                .values(price_vnd=restored_price)
            )


@requires_db
def test_stale_selection_is_rejected_before_budget_admission(
    bench_client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    server = use(monkeypatch, Server([]))

    def unexpected(*_: object) -> None:
        pytest.fail("A stale SKU must not reserve budget")

    monkeypatch.setattr(bench_advice, "reserve", unexpected)
    response = bench_client.post(
        "/api/bench/trek-fx-2-gen-4/explanation",
        headers=headers,
        json={"items": [{"slug": "jett-alloy-rear-rack", "sku": "sold-out-rack"}]},
    )
    assert response.status_code == 409, response.text
    assert not server.requests


@requires_db
def test_ungrounded_model_reply_falls_back_to_shop_summary(
    bench_client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    use(monkeypatch, Server([["Xe nặng 9.5 kg và giá 10.000.000 ₫."]]))
    response = explain(bench_client, "trek-fx-2-gen-4", ["jett-alloy-rear-rack"])
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["source"] == "fallback"
    assert body["answered"] is False
    assert body["tip"] is None
    assert "12,49 kg" in body["text"]
    assert last_turn()[:2] == ("fallback", "ungrounded")


@requires_db
def test_resilience_on_provider_budget_and_db_failures(
    bench_client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    rack = ["jett-alloy-rear-rack"]
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    no_model = explain(bench_client, items=rack).json()
    assert no_model["source"] == "fallback"
    assert no_model["tip"] is None
    assert last_turn() == ("fallback", "no_model", 0)

    use(monkeypatch, Server([["ok"]], status=529))
    failed = explain(bench_client, items=rack).json()
    assert failed["source"] == "fallback"
    assert failed["tip"] is None
    most = assistant_ai.MAX_ROUND_COST
    assert last_turn() == ("fallback", "unavailable", most)

    monkeypatch.setattr(bench_advice, "DEADLINE", 0.05)
    use(monkeypatch, Server([["ok"]], delay=1))
    timed_out = explain(bench_client, items=rack).json()
    assert timed_out["source"] == "fallback"
    assert timed_out["tip"] is None
    assert last_turn() == ("fallback", "timeout", most)
    assert spent() == 2 * most

    with Session(database_engine()) as db:
        setting = db.get(AssistantSetting, 1)
        assert setting is not None
        before = {
            "enabled": setting.enabled,
            "daily_nanodollars": setting.daily_nanodollars,
        }
    try:
        for change, reason in (
            ({"enabled": False}, "disabled"),
            ({"enabled": True, "daily_nanodollars": 1}, "budget"),
        ):
            with Session(database_engine()) as db, db.begin():
                db.execute(update(AssistantSetting).values(**change))
            body = explain(bench_client, items=rack).json()
            assert body["source"] == "fallback"
            assert body["tip"] is None
            assert last_turn() == ("fallback", reason, 0)
    finally:
        with Session(database_engine()) as db, db.begin():
            db.execute(update(AssistantSetting).values(**before))

    def broken(*_: object) -> None:
        raise SQLAlchemyError

    with monkeypatch.context() as patch:
        patch.setattr(bench_advice, "reserve", broken)
        body = explain(bench_client, items=rack).json()
        assert body["source"] == "fallback"
        assert body["tip"] is None
    assert last_turn() == ("fallback", "unavailable", 0)


@requires_db
def test_validation_origin_and_rate_limit(
    bench_client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    assert explain(bench_client, "no-such-bike").status_code == 404
    assert (
        explain(bench_client, "trek-fx-2-gen-4", ["shimano-pd-r550"]).status_code == 422
    )
    assert (
        bench_client.post(
            "/api/bench/trek-fx-2-gen-4/explanation",
            headers=headers,
            json={"items": [], "locale": "vi", "extra": 1},
        ).status_code
        == 422
    )
    assert (
        bench_client.post(
            "/api/bench/trek-fx-2-gen-4/explanation",
            json={"items": [], "locale": "vi"},
        ).status_code
        == 403
    )
    monkeypatch.setenv("TORI_CHAT_PER_MINUTE", "1")
    with Session(database_engine()) as db, db.begin():
        db.execute(delete(LoginLimit))
    statuses = [explain(bench_client).status_code for _ in range(3)]
    assert statuses[0] == 200 and 429 in statuses
