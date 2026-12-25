"""The words of the shop, and the search that leads a question to them."""

import re
from collections.abc import Iterator

import numpy as np
import pytest
import test_checkout
from sqlalchemy import delete, func, select, update
from sqlalchemy.orm import Session

from tori import knowledge
from tori.db import database_engine
from tori.demo import seed_journal
from tori.knowledge import (
    Found,
    Seed,
    asked,
    drawn_from,
    fill_vectors,
    folder,
    read,
    refresh,
    search,
    seed_knowledge,
    sentences,
    titles,
)
from tori.models import JournalPost, KnowledgeAnswer, KnowledgeText
from tori.vectors import Vector, encoder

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


def about(text: str) -> Vector:
    """A stand-in for the model: 1 for the laser, whatever the words, and 0 for the rest."""
    vector: Vector = np.zeros(384, dtype=np.float32)
    vector[1 if re.search(r"\b(?:laser|khắc tên|etch)\b", text) else 0] = 1
    return vector


def test_meaning_finds_what_shares_no_word(
    db: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    row = db.get(KnowledgeAnswer, "gift")
    assert row is not None
    row.body_vi = "Tori khắc tên lên khung bằng tia laser."
    db.execute(delete(KnowledgeText).where(KnowledgeText.source == "answer:gift"))
    refresh(db)
    question = "can you etch my initials"
    letters = [one.source for one in search(db, question, "vi", 20)]
    monkeypatch.setattr(knowledge, "encoder", lambda: about)
    while fill_vectors(db):
        pass
    assert db.scalar(select(func.count()).where(KnowledgeText.embedding.is_(None))) == 0
    (closest, *_) = search(db, question, "vi")
    assert closest.source == "answer:gift" and closest.source not in letters[:3]
    # A text that has no vector yet is still found by its letters.
    db.execute(update(KnowledgeText).values(embedding=None))
    assert [one.source for one in search(db, question, "vi", 20)] == letters


@pytest.mark.skipif(encoder() is None, reason="the search model is not downloaded")
def test_the_model_knows_other_words_for_the_same_thing() -> None:
    embed = encoder()
    assert embed is not None
    asked, same, other = (
        embed(f"query: {text}")
        for text in (
            "bố thắng mòn rồi thay ở đâu",
            "thay má phanh tại xưởng",
            "trả góp qua thẻ tín dụng",
        )
    )
    assert float(asked @ same) > float(asked @ other)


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
