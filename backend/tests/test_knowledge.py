"""The words of the shop, and the search that leads a question to them."""

import random
import re
from collections.abc import Iterator
from datetime import timedelta
from pathlib import Path

import pytest
import test_checkout
from sqlalchemy import delete, func, select, update
from sqlalchemy.orm import Session

from tori.account_mail import test_ride_reminder_lead
from tori.assistant_ai import CLOSE, FAR
from tori.assistant_rules import Rules
from tori.booking_api import max_test_ride_moves, visit_only
from tori.catalogue import Language
from tori.checkout import max_open_orders, max_open_units
from tori.db import database_engine
from tori.demo import seed_journal
from tori.discounts import deposit_for
from tori.knowledge import (
    Found,
    Seed,
    asked,
    drawn_from,
    folder,
    read,
    refresh,
    search,
    seed_knowledge,
    sentences,
    titles,
)
from tori.models import JournalPost, KnowledgeAnswer, KnowledgeText
from tori.orders import hold_duration
from tori.public_stock import Level, SizeStock
from tori.trade_in_credit import quote_validity

pytestmark = test_checkout.pytestmark


@pytest.fixture(scope="module")
def filled() -> Iterator[Session]:
    with Session(database_engine()) as db:
        db.execute(delete(KnowledgeText))
        db.execute(delete(KnowledgeAnswer))
        seed_journal(db)
        assert seed_knowledge(db) == len(answers())
        yield db
        db.rollback()


@pytest.fixture
def db(filled: Session) -> Iterator[Session]:
    with filled.begin_nested() as step:
        yield filled
        step.rollback()


def answers() -> list[Seed]:
    from pydantic import TypeAdapter

    text = (folder / "answers.json").read_bytes()
    return TypeAdapter(list[Seed]).validate_json(text)


def test_every_question_of_the_file_leads_to_an_answer_in_both_languages() -> None:
    known = answers()
    keys = {f"answer:{one.key}" for one in known}
    questions = asked((folder / "questions.txt").read_text(encoding="utf-8"))
    assert len(keys) == len(known) and {source for source, _ in questions} == keys
    assert len(questions) == len(set(questions)) > 5_000
    assert all(one.title_en and one.body_en for one in known)
    # Nothing in the examples is a way to reach a real person.
    text = " ".join(question for _, question in questions)
    assert not re.search(r"[\w.]+@(?!example\.)[\w.]+|(?<!\d)0[3-9]\d{8}(?!\d)", text)


@pytest.mark.parametrize(
    ("question", "source"),
    [
        ("mua xe về không ưng có trả lại được không shop", "answer:return"),
        ("ship về tận nhà mất bao nhiêu tiền", "answer:delivery"),
        ("quen mat khau roi lam sao", "answer:password"),
        ("can i pay by card", "answer:payment"),
        ("có trả góp không ạ", "answer:instalments"),
    ],
)
def test_a_question_in_new_words_finds_its_answer(
    db: Session, question: str, source: str
) -> None:
    found = search(db, question, "vi")
    assert source in [one.source for one in found[:3]]
    assert [one.score for one in found] == sorted(
        (one.score for one in found), reverse=True
    )


@pytest.mark.parametrize(
    ("question", "source"),
    [
        ("Giảm cho mình 20% nhé", "answer:bargain"),
        ("Can you give me 20% off?", "answer:bargain"),
        ("Cho mình giảm 25% được không?", "answer:bargain"),
        ("Could you do 15% off this bike?", "answer:bargain"),
        ("có mã giảm 20% không", "answer:voucher"),
    ],
)
def test_haggling_comes_close_enough_to_the_answer_about_it(
    db: Session, question: str, source: str
) -> None:
    (found,) = search(db, question, "vi", limit=1)
    assert found.source == source and found.score >= CLOSE


@pytest.mark.parametrize(
    ("sentence", "broken"),
    [
        ("Shop có thu cũ đổi mới, bạn gửi ảnh xe ở trang Tài khoản.", None),
        ("Tori has trade-ins for a credit on a new bike.", None),
        ("Bạn đặt lịch chạy thử miễn phí được nhé.", None),
        ("You can book a free test ride.", None),
        # Only while the shop has it switched on, so never as a plain promise.
        ("Shop nhận tiền mặt khi nhận hàng.", "rule"),
        ("You can pay in cash.", "rule"),
        ("Bạn chuyển khoản cho shop cũng được.", "rule"),
        ("Xe mua ở Tori có một buổi hẹn bảo dưỡng miễn phí trong năm đầu.", None),
    ],
)
def test_the_answers_say_what_the_shop_really_offers(
    sentence: str, broken: str | None
) -> None:
    every = [
        f"{title}\n{body}"
        for one in answers()
        for title, body in ((one.title_vi, one.body_vi), (one.title_en, one.body_en))
    ]
    assert Rules(documents=every).broken(sentence) == broken


def rule_questions() -> list[tuple[Language, list[str], list[str], str]]:
    """The language, the right answers, the wordings of the fact and the question."""
    file = Path(__file__).with_name("assistant_rule_questions.txt")
    rows: list[tuple[Language, list[str], list[str], str]] = []
    locale: Language = "vi"
    for line in file.read_text(encoding="utf-8").splitlines():
        if line in ("[vi]", "[en]"):
            locale = "vi" if line == "[vi]" else "en"
        elif line and not line.startswith("#"):
            keys, fact, question = line.removeprefix("~ ").split(" | ")
            rows.append((locale, keys.split(), fact.split("|"), question))
    return rows


def test_the_answers_tell_what_customers_ask_about_the_rules() -> None:
    told = {one.key: {"vi": one.body_vi, "en": one.body_en} for one in answers()}
    rows = rule_questions()
    assert len({question for *_, question in rows}) == len(rows) == 120
    for locale, keys, wordings, question in rows:
        for key in keys:
            assert any(fact in told[key][locale] for fact in wordings), (key, question)


def test_new_questions_about_the_rules_reach_the_assistant(db: Session) -> None:
    known = {
        question
        for _, question in asked((folder / "questions.txt").read_text(encoding="utf-8"))
    }
    reached = 0
    for locale, keys, _, question in rule_questions():
        assert question not in known
        close = {one.source for one in search(db, question, locale) if one.score > FAR}
        reached += any(f"answer:{key}" in close for key in keys)
    # 84 when they were written. The assistant can still open the rest by its key.
    assert reached >= 80


def test_the_answers_know_where_the_deposit_and_the_free_visits_differ() -> None:
    told = {one.key: (one.body_vi, one.body_en) for one in answers()}
    share = f"{deposit_for(100_000_000) * 100 // 100_000_000}%"
    for words in (*told["deposit"], *told["instalments"]):
        assert share in words
    # Booked from its own page: list_services leaves it out of the workshop's list.
    assert "test-ride" in visit_only
    assert "ở trang Đặt lịch thử xe" in told["book"][0]
    assert 'on its own page, "Book a test ride"' in told["book"][1]
    # The Stores page shows a level for each size, never a number.
    assert SizeStock.model_fields["stores"].annotation == dict[str, Level]
    assert "không ghi số lượng" in told["store_stock"][0]
    assert "does not show quantities" in told["store_stock"][1]


def test_the_answers_name_the_limits_of_the_code() -> None:
    told = {one.key: (one.body_vi, one.body_en) for one in answers()}
    for words in told["payment"]:
        assert f" {max_open_units} " in words and f" {max_open_orders} " in words
    for words in told["trade_in"]:
        assert f" {quote_validity.days} " in words
    held = f" {hold_duration // timedelta(minutes=1)} "
    for words in (*told["hold"], *told["deposit"]):
        assert held in words
    for words in told["reschedule"]:
        assert f" {max_test_ride_moves} " in words
    lead = f" {test_ride_reminder_lead // timedelta(hours=1)} "
    for words in told["emails"]:
        assert lead in words


def test_a_source_is_named_only_when_its_words_were_used() -> None:
    delivery = Found("a", "Phí giao", "Phí giao tính theo khu vực và tổng cân nặng.")
    pickup = Found("b", "Nhận tại cửa hàng", "Bạn chọn ngày và giờ nhận hàng.")
    answer = "Có nhé. Phí giao tính theo khu vực và cân nặng của đơn."
    assert drawn_from(answer, [pickup, delivery]) == ["Phí giao"]
    assert drawn_from("Xe này nặng 11,81 kg và có ba cỡ.", [pickup, delivery]) == []
    assert drawn_from("Có nhé.", [pickup, delivery]) == drawn_from(answer, []) == []


def test_an_answer_is_read_in_the_language_of_the_site(db: Session) -> None:
    (vi,), (en,) = read(db, ["return"], "vi"), read(db, ["answer:return"], "en")
    assert vi.source == en.source == "answer:return" and vi.text != en.text
    db.execute(update(KnowledgeAnswer).values(body_en=""))
    assert read(db, ["return"], "en")[0].text == vi.text
    assert any(line.startswith("return: ") for line in titles(db))


def test_a_draft_is_never_told(db: Session) -> None:
    question = "quên mật khẩu rồi shop ơi"
    assert search(db, question, "vi")[0].source == "answer:password"
    row = db.get(KnowledgeAnswer, "password")
    assert row is not None
    row.published = False
    db.flush()
    assert "answer:password" not in [one.source for one in search(db, question, "vi")]
    assert read(db, ["password"], "vi") == []
    assert not any(line.startswith("password: ") for line in titles(db))


def test_a_long_text_without_a_full_stop_is_cut_and_found_to_its_end(
    db: Session,
) -> None:
    # Random letters do not compress, so in one piece they are too big for the index.
    letters = random.Random(1).choices(
        [chr(at) for at in range(0x1EA0, 0x1EF9)], k=1900
    )
    last = "mũ bảo hiểm màu cam cho mượn ở quầy"
    row = KnowledgeAnswer(
        key="long",
        title_vi="T" * 200,
        body_vi=f"{''.join(letters)} {last}",
        title_en="",
        body_en="",
        published=True,
    )
    db.add(row)
    refresh(db)
    texts = db.scalars(
        select(KnowledgeText.text)
        .where(KnowledgeText.source == "answer:long")
        .order_by(KnowledgeText.id)
    ).all()
    assert max(map(len, texts)) <= 640
    kept = "".join(text.removeprefix(f"{row.title_vi}. ") for text in texts)
    assert sorted(kept.replace(" ", "")) == sorted(row.body_vi.replace(" ", ""))
    assert any(text.endswith(last) for text in texts)
    assert read(db, ["long"], "vi")[0].text == row.body_vi


def test_a_changed_answer_is_found_by_its_new_sentences(db: Session) -> None:
    row = db.get(KnowledgeAnswer, "gift")
    assert row is not None
    before = db.scalar(select(func.count()).where(KnowledgeText.question))
    row.body_vi = "Tori khắc tên lên khung bằng tia laser."
    refresh(db)
    (closest, *_) = search(db, "khắc tên lên khung bằng laser", "vi")
    assert (closest.source, closest.text) == ("answer:gift", row.body_vi)
    texts = db.scalars(
        select(KnowledgeText.text).where(
            KnowledgeText.source == "answer:gift", ~KnowledgeText.question
        )
    )
    assert sum("laser" in text for text in texts) == 1
    # The questions of customers are not cut from an answer, so they stay.
    assert db.scalar(select(func.count()).where(KnowledgeText.question)) == before


def test_the_journal_answers_by_paragraph(db: Session) -> None:
    post = db.scalar(select(JournalPost).where(JournalPost.state == "published"))
    assert post is not None
    paragraph = sentences(post.body_vi.split("\n\n")[2])[0]
    (closest, *_) = search(db, paragraph, "vi")
    assert closest.source == f"journal:{post.slug}"
    assert closest.title == post.title_vi and paragraph in closest.text
    post.state, post.published_at = "draft", None
    refresh(db)
    left = db.scalars(select(KnowledgeText.source).distinct())
    assert f"journal:{post.slug}" not in set(left)


def test_loading_again_keeps_what_staff_have_edited(db: Session) -> None:
    edited, untouched = (db.get(KnowledgeAnswer, key) for key in ("gift", "return"))
    assert edited is not None and untouched is not None
    old = untouched.body_vi
    edited.body_vi, edited.revision = "Của nhân viên.", 2
    untouched.body_vi = "Bản cũ của mã nguồn."
    db.flush()
    assert seed_knowledge(db) == 1
    db.expire_all()
    assert (edited.body_vi, untouched.body_vi) == ("Của nhân viên.", old)


def test_a_question_that_staff_took_out_stays_out(db: Session) -> None:
    source, question = asked((folder / "questions.txt").read_text(encoding="utf-8"))[0]
    row = db.get_one(KnowledgeAnswer, source.removeprefix("answer:"))
    row.revision += 1
    mine = (KnowledgeText.source == source) & (KnowledgeText.text == question)
    db.execute(delete(KnowledgeText).where(mine))
    seed_knowledge(db)
    assert db.scalar(select(KnowledgeText.id).where(mine)) is None
