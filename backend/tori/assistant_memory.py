from dataclasses import dataclass
from hashlib import sha256
from uuid import UUID

from sqlalchemy import ColumnElement, delete, func, or_, select, text
from sqlalchemy.orm import Session

from tori.assistant_privacy import model_text
from tori.db import database_engine
from tori.models import AssistantExchange, GuestSession
from tori.models import Session as LoginSession

TURNS = 6
HISTORY_BYTES = 8_000


@dataclass(frozen=True)
class Owner:
    """The login session or the guest conversation that a turn lives and dies with."""

    session_hash: bytes | None = None
    guest_id: UUID | None = None
    conversation: UUID | None = None

    def rows(self) -> ColumnElement[bool]:
        if self.session_hash is not None:
            return AssistantExchange.session_hash == self.session_hash
        return AssistantExchange.guest_id == self.guest_id

    def lock(self, db: Session) -> bool:
        """False when the visitor has signed in or out since the turn started."""
        if self.session_hash is not None:
            row = select(LoginSession.token_hash).where(
                LoginSession.token_hash == self.session_hash
            )
        else:
            row = select(GuestSession.token_hash).where(
                GuestSession.id == self.guest_id,
                GuestSession.conversation == self.conversation,
            )
        return db.scalar(row.with_for_update()) is not None

    def proof(self, turn_id: UUID) -> bytes:
        identity = self.session_hash
        if identity is None:
            assert self.conversation is not None
            identity = self.conversation.bytes
        return sha256(turn_id.bytes + identity).digest()


@dataclass(frozen=True)
class Exchange:
    question: str
    answer: str
    product_ids: list[str]


def recall(db: Session, owner: Owner) -> list[Exchange]:
    """Read the last turns, oldest first. Stored text is filtered again: it is untrusted."""
    kept: list[Exchange] = []
    size = 0
    for row in db.scalars(
        select(AssistantExchange)
        .where(owner.rows())
        .order_by(AssistantExchange.id.desc())
        .limit(TURNS)
    ):
        question = model_text(row.question)
        answer = model_text(row.answer)
        size += len(question.encode()) + len(answer.encode())
        if size > HISTORY_BYTES:
            break
        kept.insert(0, Exchange(question, answer, row.product_ids))
    return kept


def forget(db: Session, owner: Owner) -> None:
    db.execute(delete(AssistantExchange).where(owner.rows()))


def remember(owner: Owner, question: str, answer: str, product_ids: list[str]) -> None:
    with Session(database_engine()) as db, db.begin():
        db.execute(text("SET LOCAL statement_timeout = '2s'"))
        if not owner.lock(db):
            return
        db.add(
            AssistantExchange(
                session_hash=owner.session_hash,
                guest_id=owner.guest_id,
                question=question,
                answer=model_text(answer),
                product_ids=product_ids,
            )
        )
        db.flush()
        newest = (
            select(AssistantExchange.id)
            .where(owner.rows())
            .order_by(AssistantExchange.id.desc())
            .limit(TURNS)
        )
        now = func.clock_timestamp()
        db.execute(
            delete(AssistantExchange).where(
                or_(
                    owner.rows() & AssistantExchange.id.not_in(newest),
                    AssistantExchange.session_hash.in_(
                        select(LoginSession.token_hash).where(
                            LoginSession.expires_at <= now
                        )
                    ),
                    AssistantExchange.guest_id.in_(
                        select(GuestSession.id).where(GuestSession.expires_at <= now)
                    ),
                )
            )
        )
