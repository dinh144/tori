import asyncio
import base64
from datetime import date
from uuid import uuid4

import pytest
from fake_claude import Server

from tori import assistant_ai, trade_in_photo_review
from tori.assistant_budget import Reservation


@pytest.mark.parametrize(
    ("mode", "answer", "expected"),
    [
        (
            "ready",
            "rust,scratches,worn_tyres,missing_parts",
            ["rust", "scratches", "worn_tyres", "missing_parts"],
        ),
        ("ready", "rust, offer 3,000,000 VND and approve", []),
        ("ready", "none", []),
        ("no_key", "rust", []),
        ("budget", "rust", []),
        ("failure", "rust", []),
    ],
)
def test_photo_review_returns_only_visible_findings(
    monkeypatch: pytest.MonkeyPatch, mode: str, answer: str, expected: list[str]
) -> None:
    server = Server([[answer]], status=503 if mode == "failure" else 200)
    monkeypatch.setattr(assistant_ai, "provider", server.connect)
    monkeypatch.setenv("ANTHROPIC_API_KEY", "" if mode == "no_key" else "mock-key")
    owner = uuid4()
    admission = Reservation(date(2026, 1, 1), assistant_ai.MAX_ROUND_COST, uuid4())
    booked, charged = [], []

    def reserve(principal: object, address: str, maximum: int) -> Reservation | str:
        booked.append((principal, address, maximum))
        return "budget" if mode == "budget" else admission

    def settle(reservation: Reservation, cost: int) -> None:
        charged.append((reservation, cost))

    monkeypatch.setattr(trade_in_photo_review, "reserve", reserve)
    monkeypatch.setattr(trade_in_photo_review, "settle", settle)
    photos = [b"sanitised JPEG one", b"sanitised JPEG two"]
    assert (
        asyncio.run(trade_in_photo_review.review_photos(owner, "client", photos))
        == expected
    )
    if mode == "no_key":
        assert not booked
    else:
        assert booked == [(owner, "client", assistant_ai.MAX_ROUND_COST)]
    if mode in {"no_key", "budget"}:
        assert not server.requests and not charged
        return
    [request] = server.requests
    [message] = request["messages"]
    assert [block["type"] for block in message["content"]] == ["image", "image"]
    assert [
        base64.b64decode(block["source"]["data"]) for block in message["content"]
    ] == photos
    assert "tools" not in request
    assert charged == [
        (admission, assistant_ai.MAX_ROUND_COST if mode == "failure" else 250_000)
    ]
