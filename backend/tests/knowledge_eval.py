"""Does meaning find better answers than letters alone? Measured on written questions.

Run from backend/, with the model downloaded (python -m tori.vectors). DATABASE_URL may
name any PostgreSQL server with pgvector where databases can be created; without it a
disposable container is started. No model of a provider is asked, so it costs nothing.

  PYTHONPATH=. uv run --locked python tests/knowledge_eval.py

Every second question sets the weight and the limits, the others are only reported.
"""

from collections import defaultdict
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from unittest.mock import patch

from assistant_eval import Scratch, database_server
from sqlalchemy.orm import Session

from tori import knowledge
from tori.assistant_ai import CLOSE, FAR
from tori.db import database_engine
from tori.demo import seed_journal
from tori.vectors import encoder

here = Path(__file__).parent
kinds = {
    "vi": "accents",
    "plain": "no accents",
    "typo": "typing errors",
    "en": "English",
}


@dataclass(frozen=True)
class Asked:
    kind: str
    text: str
    source: str  # "answer:none" when nothing is written about it.


@dataclass(frozen=True)
class Hit:
    question: Asked
    place: int | None  # Among the six, counted from 1.
    given: bool  # Among the six and not too far off for the model.
    top: float  # The score of the first one.
    right: float  # The score of the right one.


def questions() -> list[Asked]:
    rows = knowledge.asked((here / "knowledge_questions.txt").read_text())
    return [
        Asked(kind, words, source)
        for source, line in rows
        for kind, _, words in [line.partition(": ")]
    ]


def measure(db: Session, asked: list[Asked]) -> list[Hit]:
    hits = []
    for one in asked:
        found = knowledge.search(db, one.text, "en" if one.kind == "en" else "vi")
        place = next(
            (n for n, hit in enumerate(found, 1) if hit.source == one.source), None
        )
        right = found[place - 1].score if place else 0
        top = found[0].score if found else 0
        hits.append(Hit(one, place, right > FAR, top, right))
    return hits


def share(hits: list[Hit], good: Callable[[Hit], bool]) -> str:
    count = sum(map(good, hits))
    return f"{count:3}/{len(hits)} {count / len(hits):4.0%}"


def report(name: str, hits: list[Hit]) -> None:
    about = [hit for hit in hits if hit.question.source != "answer:none"]
    other = [hit for hit in hits if hit.question.source == "answer:none"]
    groups = defaultdict(list)
    for hit in about:
        groups[kinds[hit.question.kind]].append(hit)
    print(f"\n{name}")
    for group, some in {"all": about, **groups}.items():
        print(
            f"  {group:14} first {share(some, lambda hit: hit.place == 1)}"
            f"   among the six {share(some, lambda hit: hit.place is not None)}"
            f"   given to the model {share(some, lambda hit: hit.given)}"
        )
    print(
        f"  without a model: right answer {share(about, lambda hit: hit.place == 1 and hit.top >= CLOSE)}"
        f"   wrong answer {share(about, lambda hit: hit.place != 1 and hit.top >= CLOSE)}"
    )
    print(
        f"  about something else: answered {share(other, lambda hit: hit.top >= CLOSE)}"
        f"   something given {share(other, lambda hit: hit.top > FAR)}"
    )


def weigh(weight: float, hits: list[Hit]) -> None:
    """One line for a weight, with the limits that would do what CLOSE and FAR promise."""
    about = [hit for hit in hits if hit.question.source != "answer:none"]
    other = sorted(hit.top for hit in hits if hit.question.source == "answer:none")
    right = sorted(hit.right for hit in about if hit.place)
    print(
        f"meaning counts {weight}: first {share(about, lambda hit: hit.place == 1)}"
        f"   among the six {share(about, lambda hit: hit.place is not None)}"
        f"   4 in 5 about something else under {other[len(other) * 4 // 5]:.2f}"
        f"   the lowest right ones {[round(one, 2) for one in right[:3]]}"
    )


def main() -> None:
    if encoder() is None:
        raise SystemExit("Download the model first: python -m tori.vectors")
    asked = questions()
    known = knowledge.asked((knowledge.folder / "questions.txt").read_text())
    examples = {line.casefold() for _, line in known}
    if copied := [one.text for one in asked if one.text.casefold() in examples]:
        raise SystemExit(f"Also among the stored examples: {copied}")
    setting, held_back = asked[::2], asked[1::2]
    with (
        database_server() as server,
        Scratch(server),
        Session(database_engine()) as db,
    ):
        seed_journal(db)
        knowledge.seed_knowledge(db)
        while knowledge.fill_vectors(db):
            pass
        for weight in (0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8):
            with patch.object(knowledge, "MEANING", weight):
                weigh(weight, measure(db, setting))
        for name, half in (("Setting half", setting), ("Held back", held_back)):
            with patch.object(knowledge, "encoder", lambda: None):
                report(f"{name}, letters alone", measure(db, half))
            report(f"{name}, letters and meaning", measure(db, half))


if __name__ == "__main__":
    main()
