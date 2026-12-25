"""What the assistant could not answer reaches staff, and what they write reaches customers."""

import json
from collections.abc import Iterator
from datetime import timedelta
from typing import Any

import pytest
import test_checkout
from fake_claude import Server
from fastapi.testclient import TestClient
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session
from test_assistant import login
from test_assistant_ai import ask, of, use_server
from test_checkout import headers, origin, staff_login

from tori.account_deletion import erase
from tori.assistant_budget import forget_old_turns
from tori.db import database_engine
from tori.main import app
from tori.models import (
    AssistantTurn,
    KnowledgeAnswer,
    KnowledgeGap,
    KnowledgeText,
    LoginLimit,
    User,
)

pytestmark = test_checkout.pytestmark
checkout_data = test_checkout.checkout_data
Data = tuple[TestClient, str, list[int]]


@pytest.fixture(autouse=True)
def clean(checkout_data: Data) -> Iterator[None]:
    def empty() -> None:
        with Session(database_engine()) as db, db.begin():
            for table in (LoginLimit, KnowledgeGap, KnowledgeAnswer, KnowledgeText):
                db.execute(delete(table))

    empty()
    yield
    empty()


@pytest.fixture
def admin() -> Iterator[TestClient]:
    with TestClient(app, base_url=origin) as client:
        staff_login(client, None)
        yield client


def gaps(admin: TestClient) -> list[dict[str, Any]]:
    response = admin.get("/api/admin/knowledge/gaps")
    assert response.status_code == 200, response.text
    return list(response.json())


def answer(**change: object) -> dict[str, object]:
    return {
        "title_vi": "Gói quà",
        "body_vi": "Tori gói quà miễn phí.",
        "title_en": "",
        "body_en": "",
        "published": True,
        "questions": ["có gói quà không"],
    } | change


def test_only_an_administrator_reads_and_teaches(checkout_data: Data) -> None:
    client, _, _ = checkout_data
    for path in ("gaps", "answers", "answers/gift"):
        assert client.get(f"/api/admin/knowledge/{path}").status_code == 401
    refused = client.put(
        "/api/admin/knowledge/answers/gift", headers=headers, json=answer()
    )
    assert refused.status_code == 401


@pytest.mark.parametrize(
    ("said", "reason"),
    [
        ("Tori chưa công bố việc gói quà.", "unknown"),
        ("Tori has not published that.", "unknown"),
        ("Bạn xem trang Cửa hàng nhé.", None),
    ],
)
def test_an_answer_without_information_is_kept_for_staff(
    checkout_data: Data,
    admin: TestClient,
    monkeypatch: pytest.MonkeyPatch,
    said: str,
    reason: str | None,
) -> None:
    client, _, _ = checkout_data
    use_server(monkeypatch, Server([["Chào bạn."], [said]]))
    ask(client, "Chào shop")
    use_server(monkeypatch, Server([[said]]))
    ask(client, "Có gói quà không, gọi mình 0912 345 678")
    if reason is None:
        assert gaps(admin) == []
        return
    (gap,) = gaps(admin)
    assert gap["reason"] == reason and gap["answer"] == said
    assert gap["before"] == "Chào shop"
    assert "gói quà" in gap["question"] and "0912" not in gap["question"]


def test_a_rating_brings_the_question_to_staff_and_takes_it_back(
    checkout_data: Data, admin: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    client, _, _ = checkout_data
    use_server(monkeypatch, Server([["Bạn xem trang Cửa hàng nhé."]]))
    (done,) = of(ask(client, "Có gói quà không?"), "done")

    def rate(helpful: bool) -> None:
        path = f"/api/chat/turns/{done['turn_id']}/rating"
        rated = client.post(path, headers=headers, json={"helpful": helpful})
        assert rated.status_code == 204

    rate(False)
    (gap,) = gaps(admin)
    assert (gap["question"], gap["reason"]) == ("Có gói quà không?", "unhelpful")
    rate(True)
    assert gaps(admin) == []


def test_a_good_rating_leaves_what_waits_for_staff(
    checkout_data: Data, admin: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    client, _, _ = checkout_data

    def asked(said: str) -> str:
        use_server(monkeypatch, Server([[said]]))
        (done,) = of(ask(client, "Có gói quà không?"), "done")
        return f"/api/chat/turns/{done['turn_id']}/rating"

    def rate(path: str, helpful: bool) -> None:
        sent = client.post(path, headers=headers, json={"helpful": helpful})
        assert sent.status_code == 204

    def kept() -> int:
        with Session(database_engine()) as db:
            return db.scalar(select(func.count()).select_from(KnowledgeGap)) or 0

    rate(asked("Bạn xem trang Cửa hàng nhé."), True)
    assert kept() == 0  # A good answer leaves nothing behind.
    unknown = asked("Tori chưa công bố việc gói quà.")
    rate(unknown, True)
    (gap,) = gaps(admin)
    assert gap["reason"] == "unknown"
    path = f"/api/admin/knowledge/gaps/{gap['id']}"
    assert admin.post(path, headers=headers, json={}).status_code == 204
    rate(unknown, False)
    assert gaps(admin) == []  # Staff have dealt with it.
    beyond = f"/api/admin/knowledge/gaps/{2**63}"  # No BIGINT holds it.
    assert admin.post(beyond, headers=headers, json={}).status_code == 422


@pytest.mark.parametrize("signed_in", [False, True])
def test_a_new_chat_and_a_deleted_account_take_the_questions_along(
    checkout_data: Data,
    admin: TestClient,
    monkeypatch: pytest.MonkeyPatch,
    signed_in: bool,
) -> None:
    client, _, _ = checkout_data
    if signed_in:
        login(client)
    use_server(monkeypatch, Server([["Tori chưa công bố việc gói quà."]]))
    ask(client, "Có gói quà không?")
    with TestClient(app, base_url=origin) as other:
        use_server(monkeypatch, Server([["Tori chưa công bố việc đó."]]))
        ask(other, "Có cho mượn xe không?")
        assert len(gaps(admin)) == 2
        if signed_in:
            with Session(database_engine()) as db, db.begin():
                gap = db.scalars(
                    select(KnowledgeGap).where(KnowledgeGap.user_id.is_not(None))
                ).one()
                user = db.get_one(User, gap.user_id)
                erase(db, user, [], [])
        else:
            assert client.delete("/api/chat/history", headers=headers).is_success
        assert [gap["question"] for gap in gaps(admin)] == ["Có cho mượn xe không?"]


def test_a_question_is_forgotten_after_ninety_days_also_without_a_model(
    checkout_data: Data, admin: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    client, _, _ = checkout_data
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    for question in ("bọc giấy hoa được ko", "có cho mượn xe không"):
        ask(client, question)
    younger, older = gaps(admin)
    with Session(database_engine()) as db, db.begin():
        for gap, days in ((younger, 89), (older, 91)):
            row = db.get(KnowledgeGap, gap["id"])
            turn = db.get(AssistantTurn, row.turn_id if row else None)
            assert turn
            turn.at -= timedelta(days=days)
    forget_old_turns(database_engine())
    assert [gap["id"] for gap in gaps(admin)] == [younger["id"]]


def test_what_staff_write_answers_the_next_question(
    checkout_data: Data, admin: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    client, _, _ = checkout_data
    use_server(monkeypatch, Server([["Tori chưa công bố việc gói quà."]]))
    ask(client, "Shop gói quà giúp mình được không?")
    (gap,) = gaps(admin)
    path = "/api/admin/knowledge/answers/gift"
    written = admin.put(path, headers=headers, json=answer(gaps=[gap["id"]]))
    assert written.status_code == 200, written.text
    assert written.json()["revision"] == 1
    # The question that led to it is taught with it, and leaves the list.
    assert sorted(written.json()["questions"]) == [
        "Shop gói quà giúp mình được không?",
        "có gói quà không",
    ]
    assert gaps(admin) == []

    server = Server([["Tori gói quà miễn phí."]])
    use_server(monkeypatch, server)
    ask(client, "gói quà giúp mình được không")
    sent = json.loads(server.requests[0]["messages"][-1]["content"])
    assert sent["shop_answers"][0]["answer"] == "Tori gói quà miễn phí."


def test_a_question_can_be_led_to_an_answer_that_is_there(
    checkout_data: Data, admin: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    client, _, _ = checkout_data
    admin.put("/api/admin/knowledge/answers/gift", headers=headers, json=answer())
    use_server(monkeypatch, Server([["Tori chưa công bố."]]))
    ask(client, "bọc giấy hoa tặng vợ được ko")
    ask(client, "câu chẳng liên quan")
    unrelated, wrapping = gaps(admin)
    base = "/api/admin/knowledge/gaps"
    taught = admin.post(
        f"{base}/{wrapping['id']}", headers=headers, json={"answer": "gift"}
    )
    assert taught.status_code == 204, taught.text
    missing = admin.post(
        f"{base}/{unrelated['id']}", headers=headers, json={"answer": "nothing"}
    )
    assert missing.status_code == 404
    dropped = admin.post(f"{base}/{unrelated['id']}", headers=headers, json={})
    assert dropped.status_code == 204
    assert gaps(admin) == []
    with Session(database_engine()) as db:
        found = set(
            db.scalars(select(KnowledgeText.text).where(KnowledgeText.question))
        )
    assert found == {"có gói quà không", "bọc giấy hoa tặng vợ được ko"}


def test_a_question_taught_meanwhile_survives_an_open_form(
    checkout_data: Data, admin: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    client, _, _ = checkout_data
    path = "/api/admin/knowledge/answers/gift"
    admin.put(path, headers=headers, json=answer())
    opened = admin.get(path).json()
    use_server(monkeypatch, Server([["Tori chưa công bố."]]))
    ask(client, "bọc giấy hoa tặng vợ được ko")
    (gap,) = gaps(admin)
    taught = admin.post(
        f"/api/admin/knowledge/gaps/{gap['id']}",
        headers=headers,
        json={"answer": "gift"},
    )
    assert taught.status_code == 204, taught.text
    saved = admin.put(
        path,
        headers=headers,
        json=answer(
            revision=opened["revision"],
            questions=["gói quà không shop"],
            removed=opened["questions"],
        ),
    )
    assert saved.status_code == 200, saved.text
    assert saved.json()["questions"] == [
        "bọc giấy hoa tặng vợ được ko",
        "gói quà không shop",
    ]


def test_an_answer_is_edited_against_its_revision(
    checkout_data: Data, admin: TestClient
) -> None:
    path = "/api/admin/knowledge/answers/gift"
    assert admin.get(path).status_code == 404
    admin.put(path, headers=headers, json=answer())
    changed = answer(
        body_vi="Phí gói quà 20.000 VND.",
        revision=1,
        questions=[],
        removed=["có gói quà không"],
    )
    assert admin.put(path, headers=headers, json=changed).json()["revision"] == 2
    # Somebody else has saved in between, or believes that the key is free.
    assert admin.put(path, headers=headers, json=changed).status_code == 409
    assert admin.put(path, headers=headers, json=answer()).status_code == 409
    shown = admin.get(path).json()
    assert (shown["body_vi"], shown["questions"]) == ("Phí gói quà 20.000 VND.", [])
    (listed,) = admin.get("/api/admin/knowledge/answers").json()
    assert (listed["key"], listed["title_vi"], listed["published"]) == (
        "gift",
        "Gói quà",
        True,
    )
    with Session(database_engine()) as db:
        texts = list(db.scalars(select(KnowledgeText.text)))
    assert texts == ["Gói quà. Phí gói quà 20.000 VND."]
