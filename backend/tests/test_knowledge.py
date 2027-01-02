"""The words of the shop, and the search that leads a question to them."""

import hashlib
import io
import random
import re
import time
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from pathlib import Path
from threading import Barrier
from types import SimpleNamespace
from uuid import uuid4

import numpy as np
import numpy.typing as npt
import pytest
import test_checkout
from sqlalchemy import delete, func, select, text, update
from sqlalchemy.orm import Session

from tori import knowledge, vectors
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
    add,
    asked,
    drawn_from,
    fill_vectors,
    folder,
    learn_meanings,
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
from tori.vectors import Embed, Vector, encoder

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
    # 108 when this was written. The assistant can still open the rest by its key.
    assert reached >= 104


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
    letters = [one.source for one in search(db, question, "en", 20)]
    monkeypatch.setattr(knowledge, "encoder", lambda: about)
    while fill_vectors(db):
        pass
    assert db.scalar(select(func.count()).where(KnowledgeText.embedding.is_(None))) == 0
    (closest, *_) = search(db, question, "en")
    assert closest.source == "answer:gift" and closest.source not in letters[:3]
    # A text that has no vector yet is still found by its letters.
    db.execute(update(KnowledgeText).values(embedding=None))
    assert [one.source for one in search(db, question, "en", 20)] == letters


def test_vietnamese_without_accents_does_not_ask_the_model(
    db: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    read_by_model: list[str] = []

    def embed(text: str) -> Vector:
        read_by_model.append(text)
        return about(text)

    monkeypatch.setattr(knowledge, "encoder", lambda: embed)
    assert search(db, "bao lau thi tien ve lai the", "vi")
    assert read_by_model == []
    assert search(db, "bao lâu thì tiền về lại thẻ", "vi")
    assert search(db, "when do I get my money back", "en")
    assert len(read_by_model) == 2


def test_two_threads_share_the_texts_that_have_no_vector(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    source = f"answer:{uuid4()}"
    both, begun = Barrier(2, timeout=15), []

    def embed(text: str) -> Vector:
        begun.append(text)
        if len(begun) <= 2:  # Neither goes on before the other has texts of its own.
            both.wait()
        return about(text)

    monkeypatch.setattr(knowledge, "encoder", lambda: embed)
    mine = KnowledgeText.source == source
    try:
        with Session(database_engine()) as db, db.begin():
            add(db, [(source, f"{source} {n}") for n in range(400)], question=True)
        with ThreadPoolExecutor(2) as pool:
            list(pool.map(learn_meanings, [database_engine()] * 2))
        with Session(database_engine()) as db:
            blank = select(KnowledgeText.id).where(
                mine, KnowledgeText.embedding.is_(None)
            )
            assert db.scalars(blank).all() == []
        assert sum(source in text for text in begun) == 400  # Each only once.
    finally:
        with Session(database_engine()) as db, db.begin():
            db.execute(delete(KnowledgeText).where(mine))


def test_a_failing_model_leaves_the_letters(
    db: Session, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    question = "bao lâu thì tiền về lại thẻ"
    monkeypatch.setattr(knowledge, "encoder", lambda: None)
    letters = search(db, question, "vi")

    def broken(text: str) -> Vector:
        raise RuntimeError(text)

    monkeypatch.setattr(knowledge, "encoder", lambda: broken)
    assert letters and search(db, question, "vi") == letters
    assert "Search model failed: RuntimeError" in caplog.text
    assert question not in caplog.text


def test_an_edited_answer_gets_a_new_vector_and_a_hidden_one_is_not_found(
    db: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(knowledge, "encoder", lambda: about)
    row = db.get(KnowledgeAnswer, "gift")
    assert row is not None
    row.body_vi = "Tori khắc tên lên khung bằng tia laser."
    taught = "is there laser work"
    add(db, [("answer:gift", taught)], question=True)
    refresh(db)
    while fill_vectors(db):
        pass
    question = "can you etch my initials"
    assert search(db, question, "en")[0].source == "answer:gift"

    row.body_vi = "Tori gói quà miễn phí."
    refresh(db)
    mine = select(KnowledgeText.text, KnowledgeText.embedding.is_(None)).where(
        KnowledgeText.source == "answer:gift"
    )
    blank = {text: empty for text, empty in db.execute(mine)}
    assert not any("laser" in text for text in blank.keys() - {taught})
    assert blank[f"{row.title_vi}. {row.body_vi}"] and not blank[taught]
    while fill_vectors(db):
        pass
    assert not any(empty for _, empty in db.execute(mine))

    row.published = False
    db.flush()
    assert "answer:gift" not in {one.source for one in search(db, question, "en", 80)}
    post = db.scalar(select(JournalPost).where(JournalPost.state == "published"))
    assert post is not None
    post.state, post.published_at = "draft", None
    refresh(db)
    found = search(db, f"{post.title_vi} laser", "vi", 80)
    assert f"journal:{post.slug}" not in {one.source for one in found}


def test_a_database_without_pgvector_leaves_the_letters(
    db: Session, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    question = "bao lâu thì tiền về lại thẻ"
    monkeypatch.setattr(knowledge, "encoder", lambda: None)
    letters = search(db, question, "vi")
    monkeypatch.setattr(knowledge, "encoder", lambda: about)
    db.execute(text("DROP EXTENSION vector CASCADE"))
    assert letters and search(db, question, "vi") == letters
    assert "Search by meaning failed: ProgrammingError" in caplog.text
    assert question not in caplog.text
    # Staff can still teach.
    row = db.get(KnowledgeAnswer, "gift")
    assert row is not None
    row.body_vi = "Tori khắc tên lên khung bằng tia laser."
    add(db, [("answer:gift", "can you etch my initials")], question=True)
    refresh(db)
    assert search(db, "khắc tên bằng tia laser", "vi")[0].source == "answer:gift"


def test_a_damaged_model_is_not_loaded(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    for name in vectors.files:
        (tmp_path / name).write_bytes(b"half a file")
    monkeypatch.setattr(vectors, "folder", tmp_path)
    vectors._loaded.cache_clear()
    try:
        assert encoder() is None and encoder() is None
        assert caplog.text.count("model.onnx is damaged") == 1
    finally:
        vectors._loaded.cache_clear()


def test_the_model_is_loaded_once_for_all_threads(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    loads: list[str] = []

    def load() -> Embed:
        loads.append("model")
        time.sleep(0.05)
        return about

    for name in vectors.files:
        (tmp_path / name).write_bytes(b"whole")
    digest = hashlib.sha256(b"whole").hexdigest()
    monkeypatch.setattr(vectors, "folder", tmp_path)
    monkeypatch.setattr(
        vectors, "files", {name: ("", digest) for name in vectors.files}
    )
    monkeypatch.setattr(vectors, "_load", load)
    vectors._loaded.cache_clear()
    try:
        with ThreadPoolExecutor(4) as pool:
            found = list(pool.map(lambda _: encoder(), range(4)))
        assert found == [about] * 4 and len(loads) == 1
    finally:
        vectors._loaded.cache_clear()


def test_the_model_reads_the_numbers_it_was_trained_with(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    given: dict[str, npt.NDArray[np.int64]] = {}

    class Session:
        def __init__(self, *_: object, **__: object) -> None: ...

        def get_inputs(self) -> list[SimpleNamespace]:
            return [SimpleNamespace(name=n) for n in ("input_ids", "attention_mask")]

        def run(
            self, _: None, inputs: dict[str, npt.NDArray[np.int64]]
        ) -> list[npt.NDArray[np.float32]]:
            given.update(inputs)
            return [np.array([[[3, 0], [3, 8]]], dtype=np.float32)]

    class Pieces:
        def __init__(self, **_: object) -> None: ...

        def encode(self, text: str) -> list[int]:
            return [int(piece) for piece in text.split()]

    monkeypatch.setattr("onnxruntime.InferenceSession", Session)
    monkeypatch.setattr("sentencepiece.SentencePieceProcessor", Pieces)
    embed = vectors._load()
    # The mean of (3, 0) and (3, 8) is (3, 4), of length 5.
    assert embed("7 0 9").tolist() == pytest.approx([0.6, 0.8])
    assert given["input_ids"].tolist() == [[0, 8, 3, 10, 2]]
    assert given["attention_mask"].tolist() == [[1] * 5]
    assert "token_type_ids" not in given
    embed("7 " * 600)
    assert given["input_ids"].shape == (1, 128)


def test_a_download_is_kept_only_when_it_is_the_right_file(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    asked_for: list[str] = []

    def answer(url: str, timeout: int) -> io.BytesIO:
        asked_for.append(url)
        return io.BytesIO(b"whole")

    digest = hashlib.sha256(b"whole").hexdigest()
    monkeypatch.setattr(vectors, "urlopen", answer)
    monkeypatch.setattr(vectors, "folder", tmp_path / "new")
    monkeypatch.setattr(vectors, "files", {"model.onnx": ("onnx/a", digest)})
    vectors.download()
    assert (tmp_path / "new" / "model.onnx").read_bytes() == b"whole"
    assert asked_for == [f"{vectors.source}onnx/a"]
    monkeypatch.setattr(vectors, "files", {"pieces.model": ("b", "0" * 64)})
    with pytest.raises(SystemExit, match="does not match"):
        vectors.download()
    assert not (tmp_path / "new" / "pieces.model").exists()


def test_the_image_holds_the_files_that_the_code_expects() -> None:
    lines = (Path(__file__).parents[1] / "Dockerfile").read_text().splitlines()
    for name, (path, digest) in vectors.files.items():
        assert (
            f"ADD --chmod=755 --checksum=sha256:{digest} "
            f"{vectors.source}{path} /embeddings/{name}"
        ) in lines


def test_a_long_text_is_cut_for_the_model() -> None:
    assert vectors.numbered([5, 0, 7]) == [0, 6, 3, 8, 2]
    long = vectors.numbered(list(range(1, 641)))
    assert len(long) == 128 and long[-2:] == [127, 2]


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
    # Other tests leave published posts of one line.
    published = select(JournalPost).where(JournalPost.state == "published")
    post = next(one for one in db.scalars(published) if one.body_vi.count("\n\n") > 2)
    paragraph = sentences(post.body_vi.split("\n\n")[2])[0]
    (closest, *_) = search(db, paragraph, "vi")
    assert closest.source == f"journal:{post.slug}"
    assert closest.title == post.title_vi and paragraph in closest.text
    post.state, post.published_at = "draft", None
    refresh(db)
    left = db.scalars(select(KnowledgeText.source).distinct())
    assert f"journal:{post.slug}" not in set(left)


def test_loading_again_keeps_what_staff_have_edited(db: Session) -> None:
    edited, untouched = (
        db.get(KnowledgeAnswer, key) for key in ("instalments", "return")
    )
    assert edited is not None and untouched is not None
    old = untouched.body_vi
    edited.body_vi, edited.body_en = "Của nhân viên.", "Written by staff."
    edited.revision = 2
    untouched.body_vi = "Bản cũ của mã nguồn."
    db.flush()
    assert seed_knowledge(db) == 1
    db.expire_all()
    assert (edited.body_vi, edited.body_en) == ("Của nhân viên.", "Written by staff.")
    assert untouched.body_vi == old


def test_a_question_that_staff_took_out_stays_out(db: Session) -> None:
    source, question = asked((folder / "questions.txt").read_text(encoding="utf-8"))[0]
    row = db.get_one(KnowledgeAnswer, source.removeprefix("answer:"))
    row.revision += 1
    mine = (KnowledgeText.source == source) & (KnowledgeText.text == question)
    db.execute(delete(KnowledgeText).where(mine))
    seed_knowledge(db)
    assert db.scalar(select(KnowledgeText.id).where(mine)) is None
