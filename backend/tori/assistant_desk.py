"""Where the shop sees what the assistant could not answer, and teaches it."""

from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Path
from pydantic import BaseModel, ConfigDict, Field, StringConstraints
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from tori.admin_audit import audit_change
from tori.auth import current_user, require_origin
from tori.db import Database
from tori.journal import administrator
from tori.knowledge import add, refresh, search
from tori.models import (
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


def words(least: int, most: int) -> StringConstraints:
    return StringConstraints(
        strip_whitespace=True,
        min_length=least,
        max_length=most,
        pattern=r"^[^\x00]*$",
    )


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

    title_vi: Annotated[str, words(1, 200)]
    body_vi: Annotated[str, words(1, 2000)]
    title_en: Annotated[str, words(0, 200)] = ""
    body_en: Annotated[str, words(0, 2000)] = ""
    published: bool
    # How customers ask for it. One that is only missing stays, for a colleague may have
    # taught it since the form was opened.
    questions: list[Annotated[str, words(1, 640)]] = Field(max_length=1000)
    removed: list[str] = Field(default=[], max_length=1000)
    # The questions without an answer that this one is written for.
    gaps: list[int] = Field(default=[], max_length=100)
    revision: int = 0  # 0 for a new answer.


class Lesson(BaseModel):
    model_config = ConfigDict(extra="forbid")

    answer: Key | None = None  # None: nothing to learn from this question.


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


def open_gap(db: Session, gap_id: int) -> KnowledgeGap:
    gap = db.get(KnowledgeGap, gap_id, with_for_update=True)
    if gap is None or gap.resolved:
        raise HTTPException(404, "Question not found")
    return gap


@router.get("/gaps")
def gaps(db: Database) -> list[Gap]:
    """Questions without a good answer, the newest 50."""
    rows = db.execute(
        select(KnowledgeGap, AssistantTurn.at)
        .join(AssistantTurn, AssistantTurn.id == KnowledgeGap.turn_id)
        .where(~KnowledgeGap.resolved)
        .order_by(AssistantTurn.at.desc())
        .limit(50)
    )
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


@router.post("/gaps/{gap_id}", status_code=204, dependencies=write)
def resolve(
    gap_id: Annotated[int, Path(gt=0, le=2**63 - 1)],
    data: Lesson,
    db: Database,
    user: Admin,
) -> None:
    """Lead a question to an answer that is there, or drop it from the list."""
    gap = open_gap(db, gap_id)
    if data.answer is not None:
        if db.get(KnowledgeAnswer, data.answer) is None:
            raise HTTPException(404, "Answer not found")
        add(db, [(f"answer:{data.answer}", gap.question)], question=True)
    gap.resolved = True
    audit_change(db, user.id, "knowledge.gap", subject_id=data.answer)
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
    if row is None:
        row = KnowledgeAnswer(key=key, revision=0)
        db.add(row)
    for name in ("title_vi", "body_vi", "title_en", "body_en", "published"):
        setattr(row, name, getattr(data, name))
    row.revision += 1
    questions = [*data.questions]
    for gap_id in data.gaps:
        gap = open_gap(db, gap_id)
        gap.resolved = True
        questions.append(gap.question)
    source = f"answer:{key}"
    db.execute(
        delete(KnowledgeText).where(
            KnowledgeText.source == source,
            KnowledgeText.question,
            KnowledgeText.text.in_(data.removed),
        )
    )
    add(db, [(source, text) for text in questions], question=True)
    refresh(db)
    result = show(db, row)
    audit_change(db, user.id, "knowledge.answer", subject_id=key)
    db.commit()
    return result
