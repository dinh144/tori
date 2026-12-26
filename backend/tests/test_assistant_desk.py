"""What the assistant could not answer reaches staff, and what they write reaches customers."""

import json
from collections.abc import Iterator
from datetime import timedelta
from typing import Any
from uuid import uuid4

import pytest
import test_checkout
from fake_claude import Server
from fastapi.testclient import TestClient
from sqlalchemy import delete, func, select, text
from sqlalchemy.orm import Session
from test_assistant import login
from test_assistant_ai import ask, of, use_server
from test_checkout import headers, origin, staff_login

from tori.account_deletion import erase
from tori.assistant_budget import forget_old_turns
from tori.db import database_engine
from tori.main import app
from tori.models import (
    AdminAuditEvent,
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


def test_a_clerk_neither_reads_nor_teaches(checkout_data: Data) -> None:
    client, _, stores = checkout_data
    staff_login(client, stores[0])
    base = "/api/admin/knowledge"
    gap = keep("có gói quà không")
    lesson = {"answer": "gift", "question": "gói quà được không"}
    for sent in (
        client.get(f"{base}/gaps"),
        client.post(f"{base}/gaps", headers=headers, json={"dismiss": [gap]}),
        client.post(f"{base}/gaps/{gap}", headers=headers, json=lesson),
        client.get(f"{base}/answers"),
        client.get(f"{base}/answers/gift"),
        client.put(f"{base}/answers/gift", headers=headers, json=answer()),
    ):
        assert sent.status_code == 403, sent.request.url
    with Session(database_engine()) as db:
        assert not db.get_one(KnowledgeGap, gap).resolved
        assert db.get(KnowledgeAnswer, "gift") is None


@pytest.mark.parametrize(
    ("said", "reason"),
    [
        ("Tori chưa công bố việc gói quà.", "unknown"),
        ("Tori has not published that.", "unknown"),
        ("Tori hasn't published that.", "unknown"),
        ("Tori hasn’t published that.", "unknown"),
        ("Tori không công bố việc gói quà.", "unknown"),
        ("Mình không tìm thấy thông tin về việc gói quà.", "unknown"),
        ("Tori không công bố số điện thoại.", None),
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
    # The question that led to it leaves the list, and its words stay out of the lesson.
    assert written.json()["questions"] == ["có gói quà không"]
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
        f"{base}/{wrapping['id']}",
        headers=headers,
        json={"answer": "gift", "question": "có bọc giấy hoa để tặng không"},
    )
    assert taught.status_code == 204, taught.text
    missing = admin.post(
        f"{base}/{unrelated['id']}",
        headers=headers,
        json={"answer": "nothing", "question": "chuyện khác"},
    )
    assert missing.status_code == 404
    dropped = admin.post(f"{base}/{unrelated['id']}", headers=headers, json={})
    assert dropped.status_code == 204
    assert gaps(admin) == []
    with Session(database_engine()) as db:
        found = set(
            db.scalars(select(KnowledgeText.text).where(KnowledgeText.question))
        )
    assert found == {"có gói quà không", "có bọc giấy hoa để tặng không"}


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
        json={"answer": "gift", "question": "có bọc giấy hoa để tặng không"},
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
        "có bọc giấy hoa để tặng không",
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


def test_a_lesson_keeps_no_sentence_of_the_customer_and_the_account_takes_it_along(
    checkout_data: Data, admin: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    client, _, _ = checkout_data
    base = "/api/admin/knowledge"
    admin.put(f"{base}/answers/gift", headers=headers, json=answer())
    use_server(monkeypatch, Server([["Tori chưa công bố."], ["Tori chưa công bố."]]))
    asked = "Gói quà ghi tặng Trần Mẫu Thử ở Thủ Đức được không"
    ask(client, asked)  # As a guest, who signs in only afterwards.
    login(client)
    ask(client, f"{asked} shop ơi")
    second, first = gaps(admin)
    assert (first["question"], second["question"]) == (asked, f"{asked} shop ơi")

    path = f"{base}/gaps/{first['id']}"
    for own in (
        asked,
        "goi qua ghi tang TRAN MAU THU o Thu Duc, duoc khong?",
        f"Ê {asked}",
    ):
        same = admin.post(
            path, headers=headers, json={"answer": "gift", "question": own}
        )
        assert (same.status_code, same.json()["detail"]) == (422, {"code": "own_words"})
        written = answer(revision=1, questions=[own], gaps=[first["id"]])
        same = admin.put(f"{base}/answers/gift", headers=headers, json=written)
        assert (same.status_code, same.json()["detail"]) == (422, {"code": "own_words"})
    # Nothing is taught without words of its own.
    bare = admin.post(path, headers=headers, json={"answer": "gift"})
    assert bare.status_code == 422
    lesson = {"answer": "gift", "question": "có ghi lời tặng lên gói quà không"}
    assert admin.post(path, headers=headers, json=lesson).status_code == 204
    written = answer(
        revision=1, questions=["ghi thiệp tặng được không"], gaps=[second["id"]]
    )
    saved = admin.put(f"{base}/answers/gift", headers=headers, json=written)
    assert saved.status_code == 200, saved.text

    def holding() -> list[str]:
        with Session(database_engine()) as db:
            return [
                table
                for table in ("knowledge_gaps", "knowledge_texts", "admin_audit_events")
                if db.scalar(
                    text(f"SELECT count(*) FROM {table} t WHERE t::text LIKE :name"),
                    {"name": "%Trần Mẫu Thử%"},
                )
            ]

    assert holding() == ["knowledge_gaps"]
    with Session(database_engine()) as db, db.begin():
        (user_id,) = set(db.scalars(select(KnowledgeGap.user_id)))
        erase(db, db.get_one(User, user_id), [], [])
    assert holding() == []


def test_no_part_of_an_answer_repeats_a_sentence_of_the_customer(
    checkout_data: Data, admin: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    client, _, _ = checkout_data
    path = "/api/admin/knowledge/answers/gift"
    first, asked = "Mình là Trần Mẫu Thử", "Gói quà ghi tặng Lê Thử Nghiệm được không"
    use_server(monkeypatch, Server([["Chào bạn."], ["Tori chưa công bố."]]))
    ask(client, first)
    ask(client, asked)
    (gap,) = gaps(admin)
    assert (gap["before"], gap["question"]) == (first, asked)

    def refused(change: dict[str, object]) -> bool:
        sent = admin.put(path, headers=headers, json=answer(**change))
        return (sent.status_code, sent.json().get("detail")) == (
            422,
            {"code": "own_words"},
        )

    # With the question named, as a draft, and in a form that names none.
    for how in ({"gaps": [gap["id"]]}, {"published": False}, {}):
        for name in ("title_vi", "body_vi", "title_en", "body_en"):
            for said in (
                asked,
                "goi  qua, ghi tang LE THU NGHIEM - duoc khong?",
                first,
            ):
                assert refused({name: f"Hỏi: {said}!", **how}), (name, said, how)
        assert refused({"questions": [asked], **how})
    assert admin.get(path).status_code == 404

    # Three words can be the name of any service, so a title may be the same.
    use_server(monkeypatch, Server([["Tori chưa công bố."]]))
    ask(client, "gói quà")
    short = gaps(admin)[0]
    assert short["question"] == "gói quà"
    saved = admin.put(path, headers=headers, json=answer(gaps=[short["id"]]))
    assert saved.status_code == 200, saved.text

    # A visitor who asks in the shop's own words does not lock the answer.
    use_server(monkeypatch, Server([["Tori chưa công bố."]]))
    ask(client, "Tori gói quà miễn phí")
    again = answer(revision=1, title_vi="Gói quà tặng")
    assert admin.put(path, headers=headers, json=again).status_code == 200


def keep(question: str, before: str | None = None) -> int:
    """A question in the review list as it stands there, whatever the chat filters out."""
    with Session(database_engine()) as db, db.begin():
        turn = AssistantTurn(
            id=uuid4(),
            mode="fallback",
            tools=[],
            stops=[],
            milliseconds=1,
            nanodollars=0,
        )
        db.add(turn)
        db.flush()
        gap = KnowledgeGap(
            turn_id=turn.id,
            question=question,
            before=before,
            answer="",
            reason="unknown",
        )
        db.add(gap)
        db.flush()
        return gap.id


long = (
    "Chào shop. Bên mình gói quà ghi tặng Trần Mẫu Thử được không? Cảm ơn shop.\n"
    "Mua hai chiếc thì có được giao cùng một ngày không"
)
contact = (
    "Chào shop, gọi lại cho mình theo số 0912 345 678 hoặc an.mau@example.test, "
    "đơn 3F2A9C1D, mã đơn TR-1001, giá 15.000.000 VND nhé"
)


@pytest.mark.parametrize(
    ("asked", "text", "allowed"),
    [
        # A piece of a longer message: six words in a row are too many, five are not.
        (long, "Bên mình gói quà ghi tặng Trần Mẫu Thử được không?", False),
        (long, "Mua hai chiếc thì có được giao cùng một ngày không", False),
        (long, long.replace("\n", " ").removesuffix(" không"), False),
        (long, "ghi tặng Trần Mẫu Thử được", False),
        (long, "GHI TANG, tran mau thu - duoc", False),
        (long, "ghi\n tặng   Trần (Mẫu) Thử… được", False),
        (long, "Khách hỏi: có được giao cùng một ngày, và hơn nữa", False),
        (long, "Thử được không? Cảm ơn shop. Mua", False),
        (long, "được giao cùng một ngày", True),
        (long, "giao trong một ngày có được không, khi mua hai chiếc", True),
        (long, "gói quà ghi tặng bạn, giao cùng một ngày không", True),
        # A phone number, an address or a code, however it is written.
        (contact, "Gọi 0912345678", False),
        (contact, "Gọi 0912.345.678 nhé", False),
        (contact, "Gọi +84 912 345 678", False),
        (contact, "Viết cho AN.MAU@example.test", False),
        (contact, "Đơn 3f2a9c1d đã giao", False),
        (contact, "Đơn 3F2A 9C1D đã giao", False),
        (contact, "Đơn TR1001 đã giao", False),
        (contact, "Gọi 0900 000 111", True),
        (contact, "Xe này giá 15.000.000 VND", True),
        (contact, "Giá 21.001.000 VND", True),
        # A short question: only the whole of it, as before.
        ("có giao hàng tận nơi không", "có giao hàng tận nơi không", False),
        ("shop có giao hàng tận nơi không ạ", "có giao hàng tận nơi không", True),
        ("gói quà", "gói quà", True),
        # Nine words are no short question, and neither is one with private details.
        ("shop ơi có giao hàng tận nơi không ạ", "có giao hàng tận nơi không", False),
        ("0912345678 có giao hàng tận nơi không", "có giao hàng tận nơi không", False),
        ("[private] có giao hàng tận nơi không", "có giao hàng tận nơi không", False),
    ],
)
def test_no_longer_piece_of_a_message_is_taught(
    checkout_data: Data, admin: TestClient, asked: str, text: str, allowed: bool
) -> None:
    path = "/api/admin/knowledge/answers"
    status = 200 if allowed else 422
    keep("câu khác", before=asked)
    other = keep(asked)
    for change in ({"body_vi": text}, {"body_en": text}, {"questions": [text]}):
        data = answer(**change)
        sent = admin.put(f"{path}/{uuid4().hex}", headers=headers, json=data)
        assert sent.status_code == status, (change, sent.text)
        if not allowed:
            assert sent.json()["detail"] == {"code": "own_words"}
    admin.put(f"{path}/gift", headers=headers, json=answer())
    lesson = {"answer": "gift", "question": text}
    if text != asked:
        sent = admin.post(
            f"/api/admin/knowledge/gaps/{other}", headers=headers, json=lesson
        )
        assert sent.status_code == (204 if allowed else 422), sent.text


def test_what_the_shop_wrote_first_may_be_asked_in_the_same_words(
    checkout_data: Data, admin: TestClient
) -> None:
    path = "/api/admin/knowledge/answers/gift"
    body = "Tori gói quà miễn phí cho mọi đơn hàng, hỏi thêm ở 0236 123 4567."
    admin.put(path, headers=headers, json=answer(body_vi=body))
    keep(f"Trên trang ghi là {body} Có đúng vậy không shop ơi")
    again = answer(body_vi=f"{body} Kèm thiệp.", revision=1)
    assert admin.put(path, headers=headers, json=again).status_code == 200


def test_an_open_chat_forgets_an_answer_that_is_changed_or_withdrawn(
    checkout_data: Data, admin: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    client, _, _ = checkout_data
    path = "/api/admin/knowledge/answers/helmet"
    said = "Tori cho mượn mũ khi thử xe."
    lent = answer(title_vi="Mượn mũ", body_vi=said, questions=["có mũ không"])
    admin.put(path, headers=headers, json=lent)

    def sent_after(change: dict[str, object]) -> str:
        """What the model is sent for the next question of a talk that heard it."""
        use_server(monkeypatch, Server([[said]]))
        ask(client, "thử xe có mũ không")
        saved = admin.put(path, headers=headers, json=lent | change)
        assert saved.status_code == 200, saved.text
        server = Server([["Bạn xem trang Cửa hàng nhé."]])
        use_server(monkeypatch, server)
        ask(client, "vậy mình khỏi mang theo nhé")
        return json.dumps(server.requests[0]["messages"], ensure_ascii=False)

    # Another way of asking changes nothing that was said.
    more: dict[str, object] = {"questions": ["mượn mũ được không"], "revision": 1}
    assert "thử xe có mũ không" in sent_after(more)
    new: dict[str, object] = {"body_vi": "Bạn tự mang mũ nhé.", "revision": 2}
    assert said not in sent_after(new)
    admin.put(path, headers=headers, json=lent | {"revision": 3})
    assert said not in sent_after({"published": False, "revision": 4})


def test_staff_page_through_the_questions_and_drop_a_page_at_once(
    checkout_data: Data, admin: TestClient
) -> None:
    with Session(database_engine()) as db, db.begin():
        for number in range(52):
            turn = AssistantTurn(
                id=uuid4(),
                mode="fallback",
                tools=[],
                stops=[],
                milliseconds=1,
                nanodollars=0,
            )
            db.add(turn)
            db.flush()
            db.add(
                KnowledgeGap(
                    turn_id=turn.id,
                    question=f"câu số {number}",
                    answer="",
                    reason="fallback",
                )
            )
            db.flush()
    base = "/api/admin/knowledge/gaps"
    shown = gaps(admin)
    assert [gap["question"] for gap in shown] == [
        f"câu số {number}" for number in range(51, 1, -1)
    ]
    older = admin.get(base, params={"before": shown[-1]["id"]}).json()
    assert [gap["question"] for gap in older] == ["câu số 1", "câu số 0"]

    ids = [gap["id"] for gap in shown]
    # A colleague has dealt with one of them in the meantime.
    admin.post(f"{base}/{ids[0]}", headers=headers, json={})
    dropped = admin.post(base, headers=headers, json={"dismiss": ids})
    assert dropped.status_code == 204, dropped.text
    assert gaps(admin) == older
    with Session(database_engine()) as db:
        logged = db.scalars(
            select(AdminAuditEvent.subject_id).where(
                AdminAuditEvent.action == "knowledge.skip",
                AdminAuditEvent.subject_id.in_(map(str, ids)),
            )
        ).all()
    assert sorted(map(str, logged)) == sorted(map(str, ids))
    for wrong in ([], [0], [2**63], [1] * 51):
        sent = admin.post(base, headers=headers, json={"dismiss": wrong})
        assert sent.status_code == 422


def test_a_question_waits_until_its_answer_is_in_use(
    checkout_data: Data, admin: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    client, _, _ = checkout_data
    base = "/api/admin/knowledge"
    path = f"{base}/answers/gift"
    use_server(monkeypatch, Server([["Tori chưa công bố."]]))
    ask(client, "bọc giấy hoa tặng vợ được ko")
    (gap,) = gaps(admin)
    lesson = {"answer": "gift", "question": "có bọc giấy hoa để tặng không"}

    def refused(response: Any) -> bool:
        assert response.status_code == 409, response.text
        assert response.json()["detail"] == {"code": "answer_not_published"}
        return [one["id"] for one in gaps(admin)] == [gap["id"]]

    # A draft written for it, a draft that is there, and an answer taken out of use.
    draft = answer(published=False)
    assert refused(
        admin.put(path, headers=headers, json={**draft, "gaps": [gap["id"]]})
    )
    assert admin.get(path).status_code == 404
    link = f"{base}/gaps/{gap['id']}"
    assert admin.put(path, headers=headers, json=draft).status_code == 200
    assert refused(admin.post(link, headers=headers, json=lesson))
    admin.put(path, headers=headers, json=answer(revision=1))
    admin.put(path, headers=headers, json=answer(revision=2, published=False))
    assert refused(admin.post(link, headers=headers, json=lesson))

    # Neither a model nor the shop's own search is given what is not in use.
    server = Server([["Mình chưa rõ."]])
    use_server(monkeypatch, server)
    ask(client, "có gói quà không")
    assert "Tori gói quà miễn phí" not in json.dumps(
        server.requests, ensure_ascii=False
    )
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    assert of(ask(client, "có gói quà không"), "text") == []

    admin.put(path, headers=headers, json=answer(revision=3))
    assert admin.post(link, headers=headers, json=lesson).status_code == 204


def test_the_change_log_tells_what_was_taught(
    checkout_data: Data, admin: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    client, _, _ = checkout_data
    base = "/api/admin/knowledge"
    path = f"{base}/answers/return"

    def last() -> tuple[str, Any, Any]:
        with Session(database_engine()) as db:
            row = db.scalars(
                select(AdminAuditEvent).order_by(AdminAuditEvent.id.desc()).limit(1)
            ).one()
            return row.action, row.target, row.changes

    rule = answer(title_vi="Trả hàng", body_vi="Trả hàng trong 9 ngày.")
    admin.put(path, headers=headers, json=rule)
    name = {"vi": "Trả hàng", "en": "Trả hàng"}
    assert last() == (
        "knowledge.answer",
        name,
        {
            "title_vi": ["Trả hàng"],
            "body_vi": ["Trả hàng trong 9 ngày."],
            "active": [True],
            "questions": [1],
        },
    )
    new = {**rule, "title_vi": "Đổi trả", "body_vi": "Trả hàng trong 90 ngày."}
    new |= {"revision": 1, "published": False}
    admin.put(path, headers=headers, json=new)
    assert last() == (
        "knowledge.answer",
        name,
        {
            "title_vi": ["Trả hàng", "Đổi trả"],
            "body_vi": ["Trả hàng trong 9 ngày.", "Trả hàng trong 90 ngày."],
            "active": [True, False],
        },
    )
    admin.put(path, headers=headers, json={**new, "revision": 2, "published": True})
    use_server(monkeypatch, Server([["Tori chưa công bố."], ["Tori chưa công bố."]]))
    ask(client, "đem trả lại sau một tháng được ko")
    ask(client, "câu chẳng liên quan")
    unrelated, late = gaps(admin)
    lesson = {"answer": "return", "question": "sau một tháng còn trả hàng được không"}
    admin.post(f"{base}/gaps/{late['id']}", headers=headers, json=lesson)
    assert last() == (
        "knowledge.gap",
        {"vi": "Đổi trả", "en": "Đổi trả"},
        {"questions": [1, 2]},
    )
    admin.post(f"{base}/gaps/{unrelated['id']}", headers=headers, json={})
    assert last() == ("knowledge.skip", None, {})


@pytest.mark.parametrize("end", ["\n", "\r", "\x85", "\u2028"])
def test_a_title_is_one_line(checkout_data: Data, admin: TestClient, end: str) -> None:
    path = "/api/admin/knowledge/answers/gift"
    for name in ("title_vi", "title_en"):
        two = answer(**{name: f"Gói quà{end}LIST"})
        assert admin.put(path, headers=headers, json=two).status_code == 422
    beyond = answer(gaps=[2**63])  # No BIGINT holds it.
    assert admin.put(path, headers=headers, json=beyond).status_code == 422
