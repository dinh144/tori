"""What the shop knows in words, and how to find what a question is about.

Staff write short answers about rules and services, and the journal gives longer advice.
Customers rarely use the words of either. So every answer also has questions that people
really ask, and the text that is closest to a new question leads to its source. The source
is then read from its own table, never from a copy here.
"""

import logging
import re
from collections import defaultdict
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, replace
from itertools import pairwise
from pathlib import Path
from textwrap import wrap
from typing import Literal

from pydantic import BaseModel, TypeAdapter
from sqlalchemy import (
    ColumnElement,
    Engine,
    Float,
    Row,
    Select,
    delete,
    func,
    or_,
    select,
    update,
)
from sqlalchemy.dialects.postgresql import distinct_on, insert
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session

from tori.accents import fold
from tori.catalogue import Language
from tori.models import JournalPost, KnowledgeAnswer, KnowledgeText
from tori.vectors import Vector, closeness, encoder

folder = Path(__file__).resolve().parents[1] / "data" / "assistant"
MEANING = 0.6  # How much it counts in a search, next to the letters.


@dataclass(frozen=True)
class Found:
    """One thing to read for a question."""

    source: str  # "answer:delivery" or "journal:chon-co-xe"
    title: str
    text: str
    score: float = 0  # How close the question came, up to 1.


def sentences(text: str) -> list[str]:
    return [line for line in re.split(r"(?<=[.!?])\s+|\n+", text.strip()) if line]


def sections(title: str, body: str) -> Iterable[str]:
    """The paragraphs of a journal post, each under its title and its heading."""
    heading = ""
    for block in re.split(r"\n{2,}", body):
        if block.startswith("#"):
            heading = block.lstrip("# ")
        elif "](http" not in block:  # Its list of sources says nothing to a customer.
            plain = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", block)
            yield ". ".join(filter(None, (title, heading, plain)))


def refresh(db: Session) -> None:
    """Cut the sentences again after an answer or a journal post has changed."""
    db.flush()
    now: set[tuple[str, str]] = set()
    for answer in db.scalars(select(KnowledgeAnswer)):
        for title, body in (
            (answer.title_vi, answer.body_vi),
            (answer.title_en, answer.body_en),
        ):
            # The index takes no line over about 2,700 bytes, so a longer one is cut.
            now |= {
                (f"answer:{answer.key}", f"{title}. {part}")
                for line in sentences(body)
                for part in wrap(line, 400)
            }
    for post in db.scalars(select(JournalPost).where(JournalPost.state == "published")):
        for title, body in (
            (post.title_vi, post.body_vi),
            (post.title_en, post.body_en),
        ):
            now |= {(f"journal:{post.slug}", part) for part in sections(title, body)}
    cut = select(KnowledgeText.id, KnowledgeText.source, KnowledgeText.text)
    known = {
        (source, text): id
        for id, source, text in db.execute(cut.where(~KnowledgeText.question))
    }
    db.execute(
        delete(KnowledgeText).where(
            KnowledgeText.id.in_([id for key, id in known.items() if key not in now])
        )
    )
    add(db, now - known.keys(), question=False)


def add(db: Session, texts: Iterable[tuple[str, str]], *, question: bool) -> None:
    rows = [
        {"source": source, "text": text, "question": question} for source, text in texts
    ]
    if rows:
        db.execute(insert(KnowledgeText).on_conflict_do_nothing(), rows)


def fill_vectors(db: Session) -> int:
    """Work out the vectors of some texts that have none yet, and tell how many."""
    if not (embed := encoder()):
        return 0
    blank = select(KnowledgeText.id, KnowledgeText.text).where(
        KnowledgeText.embedding.is_(None)
    )
    rows = db.execute(blank.limit(200).with_for_update(skip_locked=True)).all()
    if rows:
        db.execute(
            update(KnowledgeText),
            [{"id": id, "embedding": embed(_spoken(text))} for id, text in rows],
        )
    return len(rows)


def learn_meanings(engine: Engine) -> None:
    more = 1
    while more:
        with Session(engine) as db, db.begin():
            more = fill_vectors(db)


def meaning_of(question: str, locale: Language) -> Vector | None:
    """Its vector for a search. Work it out before a connection is taken."""
    if locale == "vi" and fold(question) == question.lower():
        return None
    try:
        return embed(_spoken(question)) if (embed := encoder()) else None
    except Exception as error:  # noqa: BLE001 - letters alone still find an answer
        logging.getLogger(__name__).error(
            "Search model failed: %s", type(error).__name__
        )
        return None


def _spoken(text: str) -> str:
    return f"query: {text.lower()}"  # The model was trained with this word in front.


def _closest(
    db: Session, score: ColumnElement[float], near: list[Select[int]], limit: int
) -> Sequence[Row[str, str, float]]:
    # Several of the closest texts can lead to the same source.
    texts = (
        select(KnowledgeText.source, KnowledgeText.text, score.label("score"))
        .where(or_(*(KnowledgeText.id.in_(ids) for ids in near)))
        .subquery()
    )
    closest = (
        select(texts)
        .ext(distinct_on(texts.c.source))
        .order_by(texts.c.source, texts.c.score.desc())
        .subquery()
    )
    # More than asked for: what is not published falls out in the end.
    return db.execute(
        select(closest).order_by(closest.c.score.desc()).limit(limit + 4)
    ).all()


def search(
    db: Session,
    question: str,
    locale: Language,
    limit: int = 6,
    *,
    vector: Vector | None | Literal[False] = False,
) -> list[Found]:
    """The answers and the parts of the journal that a question is closest to.

    It compares letters, which also finds what is misspelt. Half of the score leaves the
    accents out on both sides: many people type without them. Then it compares meaning,
    but not for Vietnamese without accents, which the model does not read well.
    Pass None to use only letters when a precomputed vector is unavailable.
    """
    distances = [
        KnowledgeText.text.op("<->", return_type=Float)(question),
        KnowledgeText.plain.op("<->", return_type=Float)(fold(question)),
    ]
    letters: ColumnElement[float] = 1 - (distances[0] + distances[1]) / 2
    near = [select(KnowledgeText.id).order_by(one).limit(80) for one in distances]
    rows = None
    asked_for = meaning_of(question, locale) if vector is False else vector
    if asked_for is not None:
        meaning = closeness(KnowledgeText.embedding, asked_for)
        # Even texts that have nothing in common are about 0.8 alike to the model.
        both = (1 - MEANING) * letters + MEANING * (meaning - 0.8) / 0.2
        alike = (
            select(KnowledgeText.id)
            .where(KnowledgeText.embedding.is_not(None))
            .order_by(meaning.desc())
            .limit(80)
        )
        try:
            with db.begin_nested():
                score = func.coalesce(both, letters)
                rows = _closest(db, score, [*near, alike], limit)
        except DBAPIError as error:  # The database has lost its pgvector.
            logging.getLogger(__name__).error(
                "Search by meaning failed: %s", type(error).__name__
            )
    if rows is None:
        rows = _closest(db, letters, near, limit)
    answers = {one.source: one for one in read(db, [row[0] for row in rows], locale)}
    found = []
    for source, text, points in rows:
        if source in answers:
            found.append(replace(answers[source], score=points))
        elif source.startswith("journal:"):
            found.append(Found(source, text.partition(". ")[0], text, points))
    return found[:limit]


def drawn_from(answer: str, documents: Iterable[Found]) -> list[str]:
    """The titles of what an answer was written from, the one it owes most first.

    The same words follow each other in both: at 40% of a sentence 9 in 10 of the sources
    were right on the answers of the trial runs.
    """
    owed = []
    for one in documents:
        there = _pairs(f"{one.title} {one.text}")
        said = [pairs for line in sentences(answer) if len(pairs := _pairs(line)) > 3]
        share = max((len(pairs & there) / len(pairs) for pairs in said), default=0)
        if share >= 0.4:
            owed.append((share, one.title))
    return [title for _, title in sorted(owed, reverse=True)[:2]]


def _pairs(text: str) -> set[tuple[str, str]]:
    return set(pairwise(re.findall(r"[^\W_]+", text.casefold())))


def read(db: Session, sources: Iterable[str], locale: Language) -> list[Found]:
    """Published answers by their keys, with or without "answer:" before them."""
    keys = [source.removeprefix("answer:") for source in sources]
    rows = {
        row.key: row
        for row in db.scalars(
            select(KnowledgeAnswer).where(
                KnowledgeAnswer.published, KnowledgeAnswer.key.in_(keys)
            )
        )
    }
    return [
        Found(f"answer:{key}", row.title_vi, row.body_vi)
        if locale == "vi" or not row.body_en
        else Found(f"answer:{key}", row.title_en or row.title_vi, row.body_en)
        for key in keys
        if (row := rows.get(key))
    ]


def titles(db: Session) -> list[str]:
    """What there is an answer to, so that the assistant can open one by its key."""
    rows = db.execute(
        select(KnowledgeAnswer.key, KnowledgeAnswer.title_vi)
        .where(KnowledgeAnswer.published)
        .order_by(KnowledgeAnswer.key)
    )
    return [f"{key}: {title}" for key, title in rows]


class Seed(BaseModel):
    key: str
    title_vi: str
    body_vi: str
    title_en: str
    body_en: str


def seed_knowledge(db: Session) -> int:
    """Load the answers that come with the code. What staff have edited stays theirs."""
    answers = TypeAdapter(list[Seed]).validate_json(
        (folder / "answers.json").read_bytes()
    )
    new = insert(KnowledgeAnswer).values(
        [{**answer.model_dump(), "published": True} for answer in answers]
    )
    loaded = db.scalars(
        new.on_conflict_do_update(
            index_elements=[KnowledgeAnswer.key],
            set_={
                name: new.excluded[name] for name in Seed.model_fields if name != "key"
            },
            where=(KnowledgeAnswer.revision == 1)
            & or_(
                *(
                    getattr(KnowledgeAnswer, name) != new.excluded[name]
                    for name in Seed.model_fields
                    if name != "key"
                )
            ),
        ).returning(KnowledgeAnswer.key)
    ).all()
    # Staff may have taken questions out of an answer that they edited: those stay out.
    edited = {
        f"answer:{key}"
        for key in db.scalars(
            select(KnowledgeAnswer.key).where(KnowledgeAnswer.revision > 1)
        )
    }
    questions = asked((folder / "questions.txt").read_text(encoding="utf-8"))
    add(db, [one for one in questions if one[0] not in edited], question=True)
    refresh(db)
    return len(loaded)


def asked(text: str) -> list[tuple[str, str]]:
    """The questions of the file, each with the answer that it stands under."""
    found: dict[str, list[str]] = defaultdict(list)
    key = ""
    for line in map(str.strip, text.splitlines()):
        if line.startswith("[") and line.endswith("]"):
            key = line[1:-1]
        elif line and not line.startswith("#"):
            found[key].append(line)
    return [(f"answer:{key}", line) for key, lines in found.items() for line in lines]
