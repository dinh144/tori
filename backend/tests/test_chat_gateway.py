import asyncio
from collections.abc import AsyncIterator, Iterator
from contextlib import aclosing, asynccontextmanager
from datetime import date
from types import SimpleNamespace
from uuid import uuid4

import httpx
import pytest
from fake_claude import Server
from fastapi.sse import ServerSentEvent
from fastapi.testclient import TestClient
from starlette.requests import Request

from tori import assistant_ai
from tori.assistant_budget import Reservation, record, reserve, settle
from tori.assistant_memory import Owner
from tori.assistant_privacy import model_text
from tori.db import db_session
from tori.knowledge import Found
from tori.main import app
from tori.models import AssistantTurn


def test_limits_chat_before_admission() -> None:
    def unexpected() -> None:
        raise AssertionError("chat admission must not see an oversized body")

    app.dependency_overrides[assistant_ai.start_turn] = unexpected
    try:
        with TestClient(app) as client:
            response = client.post(
                "/api/chat/stream",
                content=b" " * (32 * 1024 + 1),
                headers={"origin": "http://localhost:5173"},
            )
        assert response.status_code == 413
    finally:
        del app.dependency_overrides[assistant_ai.start_turn]


@pytest.mark.parametrize(
    ("enabled", "media", "body", "status"),
    [
        (False, "application/octet-stream", b"metadata\nphoto", 404),
        (True, "image/png", b"photo", 415),
        (True, "application/octet-stream", b"metadata", 422),
        (True, "application/octet-stream", b"not JSON\nphoto", 422),
        (
            True,
            "application/octet-stream",
            b'{"message":"What part is this?","locale":"en"}\n'
            + bytes(assistant_ai.CHAT_PHOTO_BYTES + 1),
            413,
        ),
    ],
    ids=["flag-off", "wrong-media", "no-envelope", "invalid-json", "photo-too-large"],
)
def test_photo_refusal_does_not_start_a_model_turn(
    monkeypatch: pytest.MonkeyPatch,
    enabled: bool,
    media: str,
    body: bytes,
    status: int,
) -> None:
    monkeypatch.setenv("TORI_CHAT_RUNTIME", "on")
    monkeypatch.delenv("TORI_CHAT_SHOP_TOOLS", raising=False)
    if enabled:
        monkeypatch.setenv("TORI_CHAT_SHOP_TOOLS", "on")

    def unexpected(*args: object) -> None:
        pytest.fail("A refused photo must not create a chat turn")

    monkeypatch.setattr(assistant_ai, "make_turn", unexpected)
    monkeypatch.setattr(assistant_ai, "rate_limit", lambda *args, **kwargs: None)
    monkeypatch.setitem(app.dependency_overrides, db_session, lambda: None)
    with TestClient(app) as client:
        response = client.post(
            "/api/chat/photo",
            content=body,
            headers={"origin": "http://localhost:5173", "content-type": media},
        )
    assert response.status_code == status


@pytest.fixture
def synthetic_chat(monkeypatch: pytest.MonkeyPatch) -> Iterator[list[object]]:
    answered: list[object] = []

    async def answer(turn: object) -> AsyncIterator[ServerSentEvent]:
        answered.append(turn)
        yield ServerSentEvent(event="text", data="Synthetic answer.")
        yield ServerSentEvent(event="done", data={"mode": "model"})

    def synthetic(request: Request, data: assistant_ai.ChatMessage) -> SimpleNamespace:
        return SimpleNamespace(request=request)

    monkeypatch.setattr(assistant_ai, "conversation", answer)
    app.dependency_overrides[assistant_ai.start_turn] = synthetic
    try:
        yield answered
    finally:
        del app.dependency_overrides[assistant_ai.start_turn]


@pytest.mark.parametrize("runtime", [None, "on"])
def test_runtime_unavailable_keeps_chat(
    monkeypatch: pytest.MonkeyPatch, synthetic_chat: list[object], runtime: str | None
) -> None:
    attempted: list[httpx.Request] = []

    def unavailable(request: httpx.Request) -> httpx.Response:
        attempted.append(request)
        return httpx.Response(503)

    client_factory = httpx.AsyncClient
    monkeypatch.setattr(
        httpx,
        "AsyncClient",
        lambda **kwargs: client_factory(
            transport=httpx.MockTransport(unavailable), **kwargs
        ),
    )
    if runtime is None:
        monkeypatch.delenv("TORI_CHAT_RUNTIME", raising=False)
    else:
        monkeypatch.setenv("TORI_CHAT_RUNTIME", runtime)
    with TestClient(app) as client:
        response = client.post(
            "/api/chat/stream",
            json={"message": "Synthetic question.", "locale": "en"},
            headers={"origin": "http://localhost:5173"},
        )
    assert 'event: text\ndata: "Synthetic answer."' in response.text.replace(
        "\r\n", "\n"
    )
    assert response.status_code == 200
    assert len(synthetic_chat) == 1
    assert len(attempted) == (runtime == "on")
    assert all(b"Synthetic question" not in request.content for request in attempted)


@pytest.mark.parametrize("by_visitor", [True, False])
def test_runtime_admission_rejects_full_slots(
    monkeypatch: pytest.MonkeyPatch, synthetic_chat: list[object], by_visitor: bool
) -> None:
    monkeypatch.setenv("TORI_CHAT_RUNTIME", "on")
    occupied = {
        str(index): SimpleNamespace(
            address="testclient" if by_visitor else f"192.0.2.{index}"
        )
        for index in range(1 if by_visitor else assistant_ai.RUNTIME_SLOTS)
    }
    monkeypatch.setattr(assistant_ai, "runtime_runs", occupied)
    with TestClient(app) as client:
        response = client.post(
            "/api/chat/stream",
            json={"message": "Synthetic question.", "locale": "en"},
            headers={"origin": "http://localhost:5173"},
        )
    assert '"code":"too_many"' in response.text.replace(" ", "")
    assert "event: done" in response.text
    assert not synthetic_chat


def test_runtime_interruption_continues_the_same_turn(
    monkeypatch: pytest.MonkeyPatch, synthetic_chat: list[object]
) -> None:
    monkeypatch.setenv("TORI_CHAT_RUNTIME", "on")

    class Interrupted(httpx.AsyncByteStream):
        async def __aiter__(self) -> AsyncIterator[bytes]:
            (run,) = assistant_ai.runtime_runs.values()
            await run.ready.wait()
            yield b'data: {"type":"CUSTOM","name":"text","value":{"number":1}}\n\n'
            raise httpx.ReadError("synthetic interruption")

    client_factory = httpx.AsyncClient
    monkeypatch.setattr(
        httpx,
        "AsyncClient",
        lambda **kwargs: client_factory(
            transport=httpx.MockTransport(
                lambda request: httpx.Response(200, stream=Interrupted())
            ),
            **kwargs,
        ),
    )
    with TestClient(app) as client:
        response = client.post(
            "/api/chat/stream",
            json={"message": "Synthetic question.", "locale": "en"},
            headers={"origin": "http://localhost:5173"},
        )
    assert response.status_code == 200
    assert response.text.count('"Synthetic answer."') == 1
    assert "event: done" in response.text
    assert len(synthetic_chat) == 1
    assert not assistant_ai.runtime_runs


@pytest.mark.parametrize(
    "stall", ["headers", "first_frame", "after_first_frame", "within_total_deadline"]
)
def test_runtime_deadline_falls_back_to_one_answer(
    monkeypatch: pytest.MonkeyPatch,
    synthetic_chat: list[object],
    caplog: pytest.LogCaptureFixture,
    stall: str,
) -> None:
    monkeypatch.setenv("TORI_CHAT_RUNTIME", "on")
    monkeypatch.setattr(assistant_ai, "RUNTIME_FIRST_FRAME", 0.05)
    monkeypatch.setattr(assistant_ai, "RUNTIME_DEADLINE", 0.50)
    interrupted: list[str] = []
    first_deadline: float | None = None
    frame_deadline = 0.0
    frame_timeout: asyncio.Timeout | None = None

    @asynccontextmanager
    async def controlled_timeout(deadline: float) -> AsyncIterator[None]:
        nonlocal first_deadline, frame_deadline, frame_timeout
        if first_deadline is None:
            first_deadline = deadline
        frame_deadline = deadline - first_deadline + assistant_ai.RUNTIME_FIRST_FRAME
        async with asyncio.timeout(None) as frame_timeout:
            yield

    if stall == "within_total_deadline":
        monkeypatch.setattr(asyncio, "timeout_at", controlled_timeout)

    async def wait_for_timeout() -> None:
        try:
            await asyncio.Event().wait()
        finally:
            interrupted.append(stall)

    class Stalled(httpx.AsyncByteStream):
        async def __aiter__(self) -> AsyncIterator[bytes]:
            if stall in {"after_first_frame", "within_total_deadline"}:
                (run,) = assistant_ai.runtime_runs.values()
                await run.ready.wait()
                yield b'data: {"type":"CUSTOM","name":"text","value":{"number":1}}\n\n'
                if stall == "within_total_deadline":
                    # The second frame arrives after the first-frame limit. Let
                    # asyncio cancel it if the gateway kept that earlier limit.
                    assert frame_timeout is not None
                    if frame_deadline <= 0.10:
                        frame_timeout.reschedule(asyncio.get_running_loop().time())
                        await asyncio.sleep(0)
                    await run.ready.wait()
                    yield b'data: {"type":"CUSTOM","name":"done","value":{"number":2}}\n\n'
                    return
            await wait_for_timeout()

    async def relay(request: httpx.Request) -> httpx.Response:
        if stall == "headers":
            await wait_for_timeout()
        return httpx.Response(200, stream=Stalled())

    client_factory = httpx.AsyncClient
    monkeypatch.setattr(
        httpx,
        "AsyncClient",
        lambda **kwargs: client_factory(transport=httpx.MockTransport(relay), **kwargs),
    )
    with TestClient(app) as client:
        response = client.post(
            "/api/chat/stream",
            json={"message": "Synthetic question.", "locale": "en"},
            headers={"origin": "http://localhost:5173"},
        )
    if stall == "within_total_deadline":
        assert frame_deadline == pytest.approx(0.50)
        assert not interrupted
        assert "continuing the same answer directly" not in caplog.text
    else:
        assert interrupted == [stall]
    assert response.text.count('"Synthetic answer."') == 1
    assert response.text.count("event: done") == 1
    assert len(synthetic_chat) == 1
    assert not assistant_ai.runtime_runs


@pytest.fixture
def model_turn(monkeypatch: pytest.MonkeyPatch) -> assistant_ai.Turn:
    monkeypatch.setenv("ANTHROPIC_API_KEY", "synthetic")

    @asynccontextmanager
    async def provider(key: str) -> AsyncIterator[None]:
        yield

    monkeypatch.setattr(assistant_ai, "provider", provider)
    return assistant_ai.Turn(
        assistant_ai.ChatMessage(message="Synthetic question.", locale="en"),
        Request({"type": "http", "headers": [], "client": ("192.0.2.1", 0)}),
        uuid4(),
        None,
        "Synthetic question.",
        Owner(guest_id=uuid4(), conversation=uuid4()),
        "2026-12-29",
    )


@pytest.mark.parametrize("message", ["xem xe tầm dưới 20tr", "loc xe duoi 20 trieu"])
def test_price_navigation_uses_original_current_message(
    monkeypatch: pytest.MonkeyPatch, model_turn: assistant_ai.Turn, message: str
) -> None:
    model_turn.data = assistant_ai.ChatMessage(message=message, locale="vi")
    model_turn.message = model_text(message)
    model_turn.navigation_enabled = True
    monkeypatch.setattr(
        assistant_ai, "read_up", lambda turn: ("", {"question": turn.message})
    )
    server = Server(
        [[("filter_bikes", {"max_price_vnd": 20_000_000})], ["Danh sách xe đây nhé."]]
    )

    async def check() -> None:
        async with (
            server.connect("mock-key") as client,
            aclosing(assistant_ai.rounds(client, model_turn)) as answer,
        ):
            async for event in answer:
                if event.event == "action":
                    assert event.data["args"] == {"max_price_vnd": 20_000_000}
                    break
            else:
                pytest.fail("The allowed price action was not emitted")
        payload = server.requests[0]["messages"][0]["content"]
        assert "20.000.000 VND" in payload and message not in payload

    asyncio.run(check())


@pytest.mark.parametrize("reason", ["budget", "unavailable"])
def test_blocked_or_failed_model_keeps_written_help(
    monkeypatch: pytest.MonkeyPatch, model_turn: assistant_ai.Turn, reason: str
) -> None:
    reservation = Reservation(date(2026, 12, 29), assistant_ai.MAX_TURN_COST, uuid4())
    charged: list[int] = []
    calls: list[str] = []
    monkeypatch.setattr(
        assistant_ai,
        "reserve",
        lambda *args: "budget" if reason == "budget" else reservation,
    )
    monkeypatch.setattr(
        assistant_ai, "settle", lambda admission, actual: charged.append(actual)
    )
    monkeypatch.setattr(assistant_ai, "record", lambda saved: None)
    help_text = "Contact the shop to arrange a workshop appointment."
    monkeypatch.setattr(
        assistant_ai,
        "without_model",
        lambda turn, answered: (
            Found("answer:workshop", "Workshop", help_text),
            [],
            False,
        ),
    )

    async def rounds(
        client: object, turn: assistant_ai.Turn
    ) -> AsyncIterator[ServerSentEvent]:
        calls.append("model")
        yield ServerSentEvent(event="status", data={"stage": "reading"})
        raise ValueError("Invalid model response")

    monkeypatch.setattr(assistant_ai, "rounds", rounds)

    async def check() -> None:
        events = [event async for event in assistant_ai.conversation(model_turn)]
        assert [event.data for event in events if event.event == "notice"] == [
            {"code": reason}
        ]
        assert [event.data for event in events if event.event == "text"] == [help_text]
        assert events[-1].event == "done"
        assert events[-1].data == {
            "mode": "fallback",
            "answer_matched": False,
            "product_ids": [],
            "sources": ["Workshop"],
            "turn_id": model_turn.id,
        }

    asyncio.run(check())
    assert calls == ([] if reason == "budget" else ["model"])
    assert charged == ([] if reason == "budget" else [0])


@pytest.mark.parametrize("stop_at", ["reserve", "settle"])
def test_runtime_stop_settles_inflight_budget(
    monkeypatch: pytest.MonkeyPatch, model_turn: assistant_ai.Turn, stop_at: str
) -> None:
    async def stop() -> None:
        entered, release = asyncio.Event(), asyncio.Event()
        committed = 0
        model_calls = 0
        recorded: list[str] = []
        reservation = Reservation(
            date(2026, 12, 29), assistant_ai.MAX_TURN_COST, uuid4()
        )

        async def threadpool(operation: object, *args: object) -> object:
            nonlocal committed
            if operation is reserve:
                if stop_at == "reserve":
                    entered.set()
                    await release.wait()
                committed += reservation.maximum
                return reservation
            if operation is settle:
                if stop_at == "settle":
                    entered.set()
                    await release.wait()
                item, actual = args
                assert item is reservation and isinstance(actual, int)
                committed += actual - reservation.maximum
                return None
            assert operation is record
            (saved,) = args
            assert isinstance(saved, AssistantTurn)
            recorded.append(saved.mode)
            return None

        async def rounds(
            client: object, turn: assistant_ai.Turn
        ) -> AsyncIterator[ServerSentEvent]:
            nonlocal model_calls
            model_calls += 1
            turn.spend = 17
            yield ServerSentEvent(event="text", data="Synthetic answer.")
            await asyncio.Event().wait()

        monkeypatch.setattr(assistant_ai, "run_in_threadpool", threadpool)
        monkeypatch.setattr(assistant_ai, "rounds", rounds)
        run = assistant_ai.RuntimeRun("192.0.2.1")
        producer = asyncio.create_task(run.produce(model_turn))
        if stop_at == "settle":
            for name in ("status", "text"):
                await run.ready.wait()
                assert run.frame is not None and run.frame.event.event == name
                run.deliver(run.frame)
        else:
            await entered.wait()
        run.cancel.cancel()
        await entered.wait()
        await asyncio.sleep(0)
        assert not producer.done()
        release.set()
        await producer
        assert model_calls == (stop_at == "settle")
        assert committed == (17 if stop_at == "settle" else 0)
        assert recorded == ["stopped"]

    asyncio.run(asyncio.wait_for(stop(), timeout=2))


def test_model_deadline_includes_the_thinking_frame_wait(
    monkeypatch: pytest.MonkeyPatch, model_turn: assistant_ai.Turn
) -> None:
    async def check() -> None:
        loop = asyncio.get_running_loop()
        started = loop.time()
        elapsed = 0.0
        deadlines: list[float | None] = []
        timeout_at = asyncio.timeout_at

        def track_timeout(deadline: float | None) -> asyncio.Timeout:
            deadlines.append(deadline)
            return timeout_at(deadline)

        async def rounds(
            client: object, turn: assistant_ai.Turn
        ) -> AsyncIterator[ServerSentEvent]:
            await asyncio.sleep(0)
            yield ServerSentEvent(event="text", data="The timeout should win.")

        with monkeypatch.context() as patch:
            patch.setattr(loop, "time", lambda: started + elapsed)
            patch.setattr(asyncio, "timeout_at", track_timeout)
            patch.setattr(assistant_ai, "rounds", rounds)
            patch.setattr(
                assistant_ai,
                "reserve",
                lambda *args: Reservation(date(2026, 12, 29), 0, uuid4()),
            )
            patch.setattr(assistant_ai, "settle", lambda *args: None)
            patch.setattr(assistant_ai, "record", lambda *args: None)
            async with aclosing(assistant_ai.conversation(model_turn)) as answer:
                assert (await anext(answer)).event == "status"
                elapsed = assistant_ai.DEADLINE + 1
                notice = await anext(answer)
                assert (notice.event, notice.data) == ("notice", {"code": "timeout"})
        assert deadlines == [started + assistant_ai.DEADLINE]
        assert assistant_ai.RUNTIME_DEADLINE == (
            assistant_ai.RUNTIME_FIRST_FRAME + assistant_ai.DEADLINE
        )

    asyncio.run(check())
