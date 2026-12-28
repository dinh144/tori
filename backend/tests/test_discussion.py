import os
from collections.abc import Iterator
from datetime import UTC, datetime, tzinfo
from typing import Any
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session
from test_builds import review as review_build
from test_builds import send as send_build
from test_builds import setup
from test_cash import sign_in
from test_checkout import (
    audit_actions,
    audit_mark,
    checkout_data,
    headers,
    origin,
    staff_login,
)

from tori import auth, discussion
from tori.db import database_engine
from tori.main import app
from tori.models import (
    AccountDeletion,
    DiscussionPost,
    JournalPost,
    LoginLimit,
    User,
)

__all__ = ["checkout_data"]
pytestmark = pytest.mark.skipif(
    "TORI_TEST_DATABASE_URL" not in os.environ,
    reason="Set TORI_TEST_DATABASE_URL to a migrated disposable PostgreSQL database",
)
Data = tuple[TestClient, str, list[int]]


@pytest.fixture(autouse=True)
def fresh_limits(checkout_data: Data) -> Iterator[None]:
    with Session(database_engine()) as db, db.begin():
        db.execute(delete(LoginLimit))
    yield


def browser() -> TestClient:
    return TestClient(app, base_url=origin)


def customer() -> tuple[TestClient, str]:
    client = browser()
    return client, sign_in(client)


@pytest.fixture
def staff(checkout_data: Data) -> TestClient:
    client = browser()
    staff_login(client, checkout_data[2][0])
    return client


@pytest.fixture
def article() -> str:
    slug = f"talk-{uuid4().hex}"
    with Session(database_engine()) as db, db.begin():
        db.add(
            JournalPost(
                slug=slug,
                state="published",
                published_at=func.now(),
                **{
                    f"{field}_{locale}": "x"
                    for field in ("title", "description", "body")
                    for locale in ("vi", "en")
                },
            )
        )
    return slug


def write(client: TestClient, path: str, body: str, **extra: object) -> Any:
    return client.post(
        f"/api/discussions/{path}", headers=headers, json={"body": body, **extra}
    )


def listed(client: TestClient, path: str, **params: int) -> Any:
    answer = client.get(f"/api/discussions/{path}", params=params)
    assert answer.status_code == 200, answer.text
    assert answer.headers["Cache-Control"] == "no-store"
    return answer.json()


def report(client: TestClient, kind: str, key: str, **data: object) -> Any:
    return client.post(
        f"/api/reports/{kind}/{key}", headers=headers, json={"reason": "spam", **data}
    )


def decide(
    client: TestClient, kind: str, key: str, hidden: bool, was: bool, **data: object
) -> Any:
    return client.patch(
        f"/api/staff/content/{kind}/{key}",
        headers=headers,
        json={"hidden": hidden, "was_hidden": was, "reason": "Quảng cáo", **data},
    )


def reply(client: TestClient, key: str, answer: str, before: str | None = None) -> Any:
    return client.put(
        f"/api/staff/questions/{key}/answer",
        headers=headers,
        json={"answer": answer, "before": before},
    )


def queued(client: TestClient, key: str) -> Any:
    reports = client.get("/api/staff/community").json()["reports"]
    return next((one for one in reports if one["id"] == key), None)


def test_a_question_shows_at_once_and_only_the_shop_answers(
    checkout_data: Data, staff: TestClient
) -> None:
    path = f"product/{checkout_data[1]}"
    mark = audit_mark()
    asker, email = customer()
    asked = write(asker, path, "Xe có gắn được baga không?")
    assert asked.status_code == 201, asked.text
    key = asked.json()["id"]
    seen = listed(browser(), path)
    assert seen["viewer"] == "guest" and seen["more"] is False
    [one] = seen["items"]
    assert (one["body"], one["author"], one["answer"]) == (
        "Xe có gắn được baga không?",
        None,
        None,
    )
    assert one["mine"] is False and email not in str(seen)
    assert reply(asker, key, "Tôi trả lời").status_code == 403
    waiting = staff.get("/api/staff/community").json()["questions"]
    assert next(row for row in waiting if row["id"] == key)["answer"] is None
    assert reply(staff, key, "Được nhé.").status_code == 204
    stale = reply(staff, key, "Không được.")
    assert stale.status_code == 409
    assert stale.json()["detail"]["code"] == "answer_changed"
    assert listed(browser(), path)["items"][0]["answer"] == "Được nhé."
    assert audit_actions(mark) == {"question.answer"}


def test_answered_questions_leave_the_top_of_the_staff_list(
    checkout_data: Data, staff: TestClient
) -> None:
    path = f"product/{checkout_data[1]}"
    asker, _ = customer()
    first, second, third = [
        write(asker, path, f"Câu {n}").json()["id"] for n in range(3)
    ]
    reply(staff, first, "Rồi.")
    rows = staff.get("/api/staff/community").json()["questions"]
    mine = [row["id"] for row in rows if row["id"] in (first, second, third)]
    assert mine == [second, third, first]


def test_writing_needs_a_verified_customer_and_stops_after_the_limit(
    checkout_data: Data, staff: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = f"product/{checkout_data[1]}"
    assert write(browser(), path, "x").status_code == 401
    assert write(staff, path, "x").status_code == 401
    unverified = browser()
    sign_in(unverified, verified=False)
    refused = write(unverified, path, "x")
    assert refused.json()["detail"]["code"] == "email_unverified"
    assert listed(unverified, path)["viewer"] == "unverified"
    assert listed(staff, path)["viewer"] == "staff"
    asker, email = customer()
    assert listed(asker, path)["viewer"] == "customer"
    assert asker.post(f"/api/discussions/{path}", json={"body": "x"}).status_code == 403
    for bad in ({"body": " "}, {"body": "\u200b"}, {"body": "a" * 1001}):
        assert write(asker, path, **bad).status_code == 422
    assert write(asker, path, "x", author=None).status_code == 201  # As pages send it.
    assert write(asker, path, "x", author=email).status_code == 422
    assert write(asker, path, "x", author="0901 234 567").status_code == 422
    assert write(asker, "product/none", "x").status_code == 404
    assert write(asker, "build/none", "x").status_code == 404
    monkeypatch.setattr(discussion, "posts_per_half_hour", 2)
    with Session(database_engine()) as db, db.begin():
        db.execute(delete(LoginLimit))
    for _ in range(2):
        assert write(asker, path, "x", author="Minh").status_code == 201
    full = write(asker, path, "x")
    assert full.status_code == 429
    assert full.json()["detail"]["code"] == "post_limit"


def test_newest_first_with_more_behind(checkout_data: Data) -> None:
    path = f"product/{checkout_data[1]}"
    asker, _ = customer()
    for n in range(3):
        write(asker, path, f"Câu {n}")
    page = listed(browser(), path, limit=2)
    assert [one["body"] for one in page["items"]] == ["Câu 2", "Câu 1"]
    assert page["more"] is True
    assert listed(browser(), path, limit=3)["more"] is False


def test_the_author_removes_only_their_own(checkout_data: Data, article: str) -> None:
    path = f"journal/{article}"
    author, _ = customer()
    other, _ = customer()
    key = write(author, path, "Bài hay", author="Minh").json()["id"]
    [one] = listed(author, path)["items"]
    assert (one["mine"], one["author"]) == (True, "Minh")
    url = f"/api/discussions/posts/{key}"
    assert other.delete(url, headers=headers).status_code == 404
    assert browser().delete(url, headers=headers).status_code == 401
    assert author.delete(url, headers=headers).status_code == 204
    assert listed(browser(), path)["items"] == []
    with Session(database_engine()) as db, db.begin():
        db.get_one(JournalPost, article).state = "archived"
        db.get_one(JournalPost, article).published_at = None
    assert browser().get(f"/api/discussions/{path}").status_code == 404


def test_a_reported_comment_is_hidden_with_a_reason_and_can_come_back(
    checkout_data: Data, staff: TestClient, article: str
) -> None:
    path = f"journal/{article}"
    mark = audit_mark()
    author, _ = customer()
    reader, _ = customer()
    key = write(author, path, "Mua ở trang khác rẻ hơn").json()["id"]
    assert report(browser(), "post", key).status_code == 401
    assert report(reader, "post", key, reason="x").status_code == 422
    assert report(reader, "post", key, note="Spam rõ").status_code == 204
    again = report(reader, "post", key)
    assert again.status_code == 409
    assert again.json()["detail"]["code"] == "already_reported"
    row = queued(staff, key)
    assert (row["open"], row["hidden"]) == (True, False)
    assert row["reports"] == [{"reason": "spam", "note": "Spam rõ"}]
    assert decide(staff, "post", key, True, False, reason=" ").status_code == 422
    assert decide(reader, "post", key, True, False).status_code == 403
    assert decide(staff, "post", key, True, False).status_code == 204
    assert listed(reader, path)["items"] == []
    [own] = listed(author, path)["items"]
    assert (own["hidden"], own["reason"]) == (True, "Quảng cáo")
    row = queued(staff, key)
    assert (row["open"], row["hidden"], row["decision"]) == (False, True, "Quảng cáo")
    # An old page does not undo what a colleague did.
    assert decide(staff, "post", key, False, False).status_code == 409
    assert decide(staff, "post", key, False, True, reason="Nhầm").status_code == 204
    [back] = listed(reader, path)["items"]
    assert (back["hidden"], back["reason"]) == (False, None)
    assert audit_actions(mark) == {"post.moderate"}
    # Nothing was open any more: the reason is the one of the post itself.
    assert queued(staff, key)["decision"] == "Nhầm"


def test_keeping_closes_the_report_and_records_why(
    checkout_data: Data, staff: TestClient, article: str
) -> None:
    mark = audit_mark()
    author, _ = customer()
    key = write(author, f"journal/{article}", "Bài hay").json()["id"]
    # Staff report too, so they can act on what no customer reported.
    assert report(staff, "post", key).status_code == 204
    kept = decide(staff, "post", key, False, False, reason="Không vi phạm")
    assert kept.status_code == 204
    row = queued(staff, key)
    assert (row["open"], row["decision"]) == (False, "Không vi phạm")
    assert audit_actions(mark) == {"report.close"}
    admin = browser()
    staff_login(admin, None)
    log = admin.get("/api/admin/audit", params={"action": "report.close"}).json()
    assert log["entries"][0]["reason"] == "Không vi phạm"
    assert "Bài hay" not in str(log)


def test_a_later_decision_leaves_the_earlier_one_in_the_log(
    checkout_data: Data, staff: TestClient, article: str
) -> None:
    author, _ = customer()
    key = write(author, f"journal/{article}", "Bài hay").json()["id"]
    for reason in ("Không vi phạm", "Vẫn không vi phạm"):
        reader, _ = customer()
        assert report(reader, "post", key).status_code == 204
        kept = decide(staff, "post", key, False, False, reason=reason)
        assert kept.status_code == 204
    assert queued(staff, key)["decision"] == "Vẫn không vi phạm"
    admin = browser()
    staff_login(admin, None)
    log = admin.get("/api/admin/audit", params={"action": "report.close"}).json()
    reasons = [entry["reason"] for entry in log["entries"][:2]]
    assert reasons == ["Vẫn không vi phạm", "Không vi phạm"]


def test_a_sign_in_of_somebody_else_does_not_reset_the_limit(
    article: str, checkout_data: Data, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Late in the window: signing in clears the counts that are over 30 minutes old.
    late = datetime.now(UTC).replace(minute=59, second=0, microsecond=0)

    class Clock(datetime):
        @classmethod
        def now(cls, tz: tzinfo | None = None) -> "Clock":
            return cls.fromtimestamp(late.timestamp(), tz)

    author, _ = customer()
    monkeypatch.setattr(auth, "datetime", Clock)
    monkeypatch.setattr(discussion, "posts_per_half_hour", 1)
    assert write(author, f"journal/{article}", "x").status_code == 201
    customer()
    assert write(author, f"journal/{article}", "x").status_code == 429


def test_a_reported_build_goes_through_the_build_review(
    checkout_data: Data, staff: TestClient
) -> None:
    author, _ = customer()
    reader, _ = customer()
    build = send_build(author, setup(author, checkout_data[1])).json()["id"]
    assert report(reader, "build", build).status_code == 404  # Not public yet.
    assert write(reader, f"build/{build}", "x").status_code == 404
    review_build(staff, build, approved=True)
    assert write(reader, f"build/{build}", "Đẹp quá").status_code == 201
    assert report(reader, "build", build).status_code == 204
    mark = audit_mark()
    assert decide(staff, "build", build, True, False).status_code == 204
    assert audit_actions(mark) == {"build.review", "report.close"}
    notices = author.get("/api/me/notices").json()["items"]
    assert {(notice["kind"], notice["reference"]) for notice in notices} == {
        ("build_approved", build),
        ("build_refused", build),
    }
    [mine] = author.get("/api/me/launch-builds").json()["builds"]
    assert (mine["state"], mine["reason"]) == ("rejected", "Quảng cáo")
    assert browser().get(f"/api/discussions/build/{build}").status_code == 404
    # A build keeps no reason when it comes back, so with no report left to hold one
    # that is done on the page of the builds.
    refused = decide(staff, "build", build, False, True)
    assert refused.json()["detail"]["code"] == "no_open_report"
    review_build(staff, build, approved=True, state="rejected")
    assert len(listed(browser(), f"build/{build}")["items"]) == 1


def test_a_hidden_question_takes_its_answer_with_it(
    checkout_data: Data, staff: TestClient
) -> None:
    path = f"product/{checkout_data[1]}"
    author, _ = customer()
    key = write(author, path, "Số nhà tôi là 5").json()["id"]
    reply(staff, key, "Cảm ơn bạn.")
    assert decide(staff, "post", key, True, False).status_code == 204
    assert listed(browser(), path)["items"] == []
    assert report(author, "post", key).status_code == 404
    with Session(database_engine()) as db:
        assert db.get_one(DiscussionPost, UUID(key)).answer == "Cảm ơn bạn."


def test_reporting_stops_after_the_limit(
    checkout_data: Data, article: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    author, _ = customer()
    reader, _ = customer()
    keys = [write(author, f"journal/{article}", "x").json()["id"] for _ in range(2)]
    monkeypatch.setattr(discussion, "reports_per_half_hour", 1)
    with Session(database_engine()) as db, db.begin():
        db.execute(delete(LoginLimit))
    assert report(reader, "post", keys[0]).status_code == 204
    assert report(reader, "post", keys[1]).json()["detail"]["code"] == "report_limit"


def test_posts_are_in_the_data_file_and_go_with_the_account(
    checkout_data: Data, staff: TestClient
) -> None:
    path = f"product/{checkout_data[1]}"
    author, email = customer()
    reader, _ = customer()
    admin = browser()
    staff_login(admin, None)
    key = write(author, path, "Câu hỏi riêng", author="Minh").json()["id"]
    other = write(reader, path, "Của người khác").json()["id"]
    assert report(author, "post", other, note="Ghi chú riêng").status_code == 204
    data = author.post("/api/me/export", headers=headers).json()
    [post] = data["questions_and_comments"]
    assert (post["body"], post["author"]) == ("Câu hỏi riêng", "Minh")
    [sent] = data["reports"]
    assert (sent["reason"], sent["note"]) == ("spam", "Ghi chú riêng")
    assert author.post("/api/me/deletion", headers=headers).status_code in (200, 201)
    with Session(database_engine()) as db:
        asked = db.scalar(
            select(AccountDeletion.id)
            .join(User, User.id == AccountDeletion.user_id)
            .where(User.email == email)
        )
    done = admin.post(f"/api/admin/account-deletions/{asked}/confirm", headers=headers)
    assert done.status_code == 204, done.text
    assert [one["id"] for one in listed(browser(), path)["items"]] == [other]
    assert queued(staff, other) is None
    with Session(database_engine()) as db:
        assert db.get(DiscussionPost, UUID(key)) is None


def test_the_queue_shows_a_build_and_a_comment_under_it(
    checkout_data: Data, staff: TestClient
) -> None:
    author, _ = customer()
    reader, _ = customer()
    build = send_build(author, setup(author, checkout_data[1])).json()["id"]
    review_build(staff, build, approved=True)
    comment = write(author, f"build/{build}", "Cảm ơn mọi người").json()["id"]
    for kind, key in (("build", build), ("post", comment)):
        assert report(reader, kind, key).status_code == 204
        row = queued(staff, key)
        assert (row["kind"], row["open"], row["decision"]) == (kind, True, None)
        assert row["link"] == "/launch?section=builds"
    assert decide(staff, "build", build, True, False).status_code == 204
    assert queued(staff, build)["decision"] == "Quảng cáo"


def test_staff_cannot_decide_on_what_is_gone_or_already_decided(
    checkout_data: Data, staff: TestClient, article: str
) -> None:
    author, _ = customer()
    gone = str(uuid4())
    for kind in ("post", "review", "build"):
        assert report(author, kind, gone).status_code == 404
    assert decide(staff, "post", gone, True, False).status_code == 404
    assert reply(staff, gone, "x").status_code == 404
    comment = write(author, f"journal/{article}", "Bài hay").json()["id"]
    assert reply(staff, comment, "x").status_code == 404  # Only questions have answers.
    nothing_open = decide(staff, "post", comment, False, False)
    assert nothing_open.json()["detail"]["code"] == "content_changed"
    question = write(author, f"product/{checkout_data[1]}", "Có baga?").json()["id"]
    assert reply(staff, question, "Có.").status_code == 204
    late = reply(staff, question, "Không.")
    assert late.json()["detail"]["code"] == "answer_changed"
    assert reply(staff, question, "Có chứ.", before="Có.").status_code == 204
    author.cookies.clear()
    assert listed(author, f"product/{checkout_data[1]}")["viewer"] == "guest"
