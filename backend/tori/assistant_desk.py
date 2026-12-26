"""Where the shop sees what the assistant could not answer, and teaches it."""

import re
import unicodedata
from datetime import datetime
from itertools import chain
from typing import Annotated, Any, Self

from fastapi import APIRouter, Depends, HTTPException, Path
from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    model_validator,
)
from sqlalchemy import delete, func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from tori.admin_audit import AuditField, audit_change, changed, fields
from tori.assistant_privacy import personal_details
from tori.auth import current_user, require_origin
from tori.db import Database
from tori.journal import administrator
from tori.knowledge import add, refresh, search
from tori.models import (
    AssistantExchange,
    AssistantTurn,
    KnowledgeAnswer,
    KnowledgeGap,
    KnowledgeText,
    User,
)

router = APIRouter(prefix="/admin/knowledge", dependencies=[Depends(administrator)])
write = [Depends(require_origin)]
Admin = Annotated[User, Depends(current_user)]
Key = Annotated[
    str, StringConstraints(max_length=60, pattern=r"^[a-z0-9]+([_-][a-z0-9]+)*$")
]


Id = Annotated[int, Field(gt=0, le=2**63 - 1)]


def words(least: int, most: int) -> StringConstraints:
    return StringConstraints(
        strip_whitespace=True,
        min_length=least,
        max_length=most,
        pattern=r"^[^\x00]*$",
    )


def line(least: int) -> StringConstraints:
    """A title stands in a list that the assistant reads: a line of its own would add to it."""
    return StringConstraints(
        strip_whitespace=True,
        min_length=least,
        max_length=200,
        pattern=r"^[^\x00-\x1f\x7f-\x9f\u2028\u2029]*$",
    )


def plain(text: str) -> str:
    """Only the words, so that a comma, a capital or an accent makes no other question."""
    letters = unicodedata.normalize("NFD", text.casefold()).replace("đ", "d")
    bare = "".join(char for char in letters if not unicodedata.combining(char))
    return " ".join(re.findall(r"\w+", bare))


def in_own_words(asked: str, texts: list[str]) -> None:
    """The customer's sentence goes with their account, so no lesson may repeat it."""
    said = plain(asked)
    for text in map(plain, texts):
        if text == said or (said.count(" ") > 2 and f" {said} " in f" {text} "):
            raise HTTPException(422, detail={"code": "own_words"})


def runs(text: str) -> set[str]:
    """Every six words that follow each other."""
    said = plain(text).split()
    return {" ".join(said[at : at + 6]) for at in range(len(said) - 5)}


def shows(text: str, detail: str) -> bool:
    """Whether a number, address or code stands in plain words, however it is spaced."""
    bare = plain(detail)
    if "@" not in detail:  # "Order number 3F2A9C1D": only the code counts.
        bare = re.sub(r"^(?:[^\W\d]+ )+(?=.*\d)", "", bare)
    bare = bare.replace(" ", "")
    bare = re.sub(r"^(?:(?:00)?84|0)(?=\d{8,10}$)", "", bare)  # +84 912 is 0912.
    spaced = " ?".join(bare)
    if len(bare) < 8:  # A short code is no part of a price.
        spaced = rf"(?<!\d){spaced}(?!\d)"
    return len(bare) > 3 and re.search(spaced, text) is not None


def nothing_copied(db: Session, new: list[str], old: list[str]) -> None:
    """No longer piece of what a visitor wrote may enter an answer, by whichever form.

    That is six words in a row, or a detail that leads to them. A message of up to eight
    words can be a common question, so only the whole of it counts, and three words or
    fewer can be the name of any service. What the shop had written before stays, also
    when a visitor asks in the same words.
    """
    after, before = (
        "|".join(f" {plain(text)} " for text in texts) for texts in (new, old)
    )
    fresh = set().union(*map(runs, new)).difference(*map(runs, old))
    # shortcut: the newest 5,000 questions, keep the plain words in a column beyond that
    kept = (
        select(KnowledgeGap.question, KnowledgeGap.before)
        .order_by(KnowledgeGap.id.desc())
        .limit(5000)
    )
    for asked in chain.from_iterable(db.execute(kept)):
        if not asked:
            continue
        said = plain(asked)
        # Finding details is slow. One without a digit or an @ is spelled out in words.
        details = personal_details(asked) if re.search(r"[\d@]", asked) else []
        short = said.count(" ") < 8 and not details and "[private]" not in asked
        if (
            (said.count(" ") > 2 and f" {said} " in after and f" {said} " not in before)
            or (not short and not fresh.isdisjoint(runs(asked)))
            or any(shows(after, one) and not shows(before, one) for one in details)
        ):
            raise HTTPException(422, detail={"code": "own_words"})


def in_use(row: KnowledgeAnswer) -> None:
    """Nobody is answered from a draft, so no question may leave the list for one."""
    if not row.published:
        raise HTTPException(409, detail={"code": "answer_not_published"})


class Summary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    key: str
    title_vi: str
    published: bool


class Answer(Summary):
    body_vi: str
    title_en: str
    body_en: str
    revision: int
    questions: list[str] = []


class Edit(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title_vi: Annotated[str, line(1)]
    body_vi: Annotated[str, words(1, 2000)]
    title_en: Annotated[str, line(0)] = ""
    body_en: Annotated[str, words(0, 2000)] = ""
    published: bool
    # How customers ask for it. One that is only missing stays, for a colleague may have
    # taught it since the form was opened.
    questions: list[Annotated[str, words(1, 640)]] = Field(max_length=1000)
    removed: list[str] = Field(default=[], max_length=1000)
    # The questions without an answer that this one is written for.
    gaps: list[Id] = Field(default=[], max_length=100)
    revision: int = 0  # 0 for a new answer.


class Lesson(BaseModel):
    model_config = ConfigDict(extra="forbid")

    answer: Key | None = None  # None: nothing to learn from this question.
    # How customers ask it, written by staff.
    question: Annotated[str, words(1, 640)] | None = None

    @model_validator(mode="after")
    def complete(self) -> Self:
        if (self.answer is None) != (self.question is None):
            raise ValueError("An answer needs a question, and a question an answer")
        return self


class Dismissal(BaseModel):
    model_config = ConfigDict(extra="forbid")

    dismiss: list[Id] = Field(min_length=1, max_length=50)


class Gap(BaseModel):
    id: int
    question: str
    before: str | None
    answer: str
    reason: str
    at: datetime
    closest: str | None  # The answer that it may be about, by its key.


def show(db: Session, row: KnowledgeAnswer) -> Answer:
    questions = db.scalars(
        select(KnowledgeText.text)
        .where(KnowledgeText.source == f"answer:{row.key}", KnowledgeText.question)
        .order_by(KnowledgeText.id)
    )
    return Answer.model_validate(row).model_copy(update={"questions": list(questions)})


def written(one: Answer | Edit) -> list[str]:
    return [one.title_vi, one.body_vi, one.title_en, one.body_en, *one.questions]


def title(row: KnowledgeAnswer) -> dict[str, str]:
    return {"vi": row.title_vi, "en": row.title_en or row.title_vi}


def question_count(db: Session, key: str) -> int:
    return db.scalars(
        select(func.count()).where(
            KnowledgeText.source == f"answer:{key}", KnowledgeText.question
        )
    ).one()


def kept(db: Session, row: KnowledgeAnswer) -> dict[AuditField, Any]:
    """What the change log may hold: of the questions, only how many there are."""
    return {
        **fields(row, "title_vi", "body_vi", "title_en", "body_en"),
        "active": row.published,
        "questions": question_count(db, row.key),
    }


def open_gap(db: Session, gap_id: int) -> KnowledgeGap:
    gap = db.get(KnowledgeGap, gap_id, with_for_update=True)
    if gap is None or gap.resolved:
        raise HTTPException(404, "Question not found")
    return gap


@router.get("/gaps")
def gaps(db: Database, before: Id | None = None) -> list[Gap]:
    """Questions without a good answer, the newest 50, or the 50 before a question."""
    waiting = (
        select(KnowledgeGap, AssistantTurn.at)
        .join(AssistantTurn, AssistantTurn.id == KnowledgeGap.turn_id)
        .where(~KnowledgeGap.resolved)
    )
    if before is not None:
        waiting = waiting.where(KnowledgeGap.id < before)
    rows = db.execute(waiting.order_by(KnowledgeGap.id.desc()).limit(50))
    return [
        Gap(
            id=gap.id,
            question=gap.question,
            before=gap.before,
            answer=gap.answer,
            reason=gap.reason,
            at=at,
            closest=next(
                (
                    found.source.removeprefix("answer:")
                    for found in search(db, gap.question, "vi")
                    # A guess that is far off would only be confirmed by mistake.
                    if found.source.startswith("answer:") and found.score > 0.4
                ),
                None,
            ),
        )
        for gap, at in rows
    ]


@router.post("/gaps", status_code=204, dependencies=write)
def dismiss(data: Dismissal, db: Database, user: Admin) -> None:
    """Drop many at once. One that a colleague has dealt with is left as it is."""
    dropped = db.scalars(
        update(KnowledgeGap)
        .where(KnowledgeGap.id.in_(data.dismiss), ~KnowledgeGap.resolved)
        .values(resolved=True)
        .returning(KnowledgeGap.id)
    ).all()
    for gap_id in dropped:
        audit_change(db, user.id, "knowledge.skip", subject_id=gap_id, changes={})
    db.commit()


@router.post("/gaps/{gap_id}", status_code=204, dependencies=write)
def resolve(
    gap_id: Annotated[Id, Path()],
    data: Lesson,
    db: Database,
    user: Admin,
) -> None:
    """Lead questions like this to an answer that is there, or drop it from the list."""
    if data.answer is None or data.question is None:
        open_gap(db, gap_id).resolved = True
        audit_change(db, user.id, "knowledge.skip", subject_id=gap_id, changes={})
        db.commit()
        return
    # The answer first, as when it is written.
    row = db.get(KnowledgeAnswer, data.answer, with_for_update=True)
    if row is None:
        raise HTTPException(404, "Answer not found")
    in_use(row)
    gap = open_gap(db, gap_id)
    in_own_words(gap.question, [data.question])
    nothing_copied(db, [data.question], [])
    before = question_count(db, row.key)
    add(db, [(f"answer:{row.key}", data.question)], question=True)
    gap.resolved = True
    audit_change(
        db,
        user.id,
        "knowledge.gap",
        subject_id=row.key,
        target=title(row),
        changes=changed(
            {"questions": before}, {"questions": question_count(db, row.key)}
        ),
    )
    db.commit()


@router.get("/answers")
def answers(db: Database) -> list[Summary]:
    rows = db.scalars(select(KnowledgeAnswer).order_by(KnowledgeAnswer.title_vi))
    return [Summary.model_validate(row) for row in rows]


@router.get("/answers/{key}")
def answer(key: Annotated[Key, Path()], db: Database) -> Answer:
    row = db.get(KnowledgeAnswer, key)
    if row is None:
        raise HTTPException(404, "Answer not found")
    return show(db, row)


@router.put("/answers/{key}", dependencies=write)
def write_answer(
    key: Annotated[Key, Path()], data: Edit, db: Database, user: Admin
) -> Answer:
    row = db.get(KnowledgeAnswer, key, with_for_update=True)
    if (row.revision if row else 0) != data.revision:
        raise HTTPException(409, "Answer changed; reload it first")
    before, called = (kept(db, row), title(row)) if row else (None, None)
    nothing_copied(db, written(data), written(show(db, row)) if row else [])
    if row is None:
        row = KnowledgeAnswer(key=key, revision=0)
        db.add(row)
    for name in ("title_vi", "body_vi", "title_en", "body_en", "published"):
        setattr(row, name, getattr(data, name))
    row.revision += 1
    try:
        db.flush()
    except IntegrityError as error:  # Somebody else took the key at the same time.
        db.rollback()
        raise HTTPException(409, "Answer changed; reload it first") from error
    if data.gaps:
        in_use(row)
    for gap_id in data.gaps:
        gap = open_gap(db, gap_id)
        in_own_words(gap.question, data.questions)
        gap.resolved = True
    source = f"answer:{key}"
    db.execute(
        delete(KnowledgeText).where(
            KnowledgeText.source == source,
            KnowledgeText.question,
            KnowledgeText.text.in_(data.removed),
        )
    )
    add(db, [(source, text) for text in data.questions], question=True)
    refresh(db)
    result = show(db, row)
    changes = changed(before, kept(db, row))
    if before and before["active"] and changes.keys() - {"questions"}:
        # An open chat would go on repeating the old answer from its last turns.
        db.execute(delete(AssistantExchange))
    audit_change(
        db,
        user.id,
        "knowledge.answer",
        subject_id=key,
        target=called or title(row),
        changes=changes,
    )
    db.commit()
    return result
