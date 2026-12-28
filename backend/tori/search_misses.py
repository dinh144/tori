"""Words that customers searched and the shop had nothing for, to decide what to stock.

Only the words, the day and a count are kept: nothing says who searched, or at what time.
"""

import re
import unicodedata
from datetime import date, datetime, timedelta
from hashlib import blake2b
from typing import Literal

from fastapi import APIRouter, Depends, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy import Engine, delete, func, select
from sqlalchemy.dialects.postgresql import aggregate_order_by, insert
from sqlalchemy.orm import Session

from tori import popularity
from tori.accents import fold
from tori.assistant_privacy import holds_private
from tori.auth import client_address, require_origin
from tori.catalogue import search_matches, visible_variants
from tori.db import Database
from tori.journal import administrator
from tori.models import SearchMiss, Variant
from tori.rates import database_time, local_time

router = APIRouter()
kept_days = 90
# shortcut: a flood of made-up words can use up a day's room and hide that day's new real
# ones; limit each address too if that is ever seen.
new_each_day = 1000
# Longer text is hardly a product: more often a name with an address, which the pattern
# filter misses when it is typed without accents.
most_words = 8
list_length = 50


class Searched(BaseModel):
    q: str = Field(max_length=80)


class Miss(BaseModel):
    words: str
    times: int
    last: date


def finds(db: Session, words: str) -> bool:
    matches = search_matches(words.split())
    query = select(matches.c.id).join(Variant, Variant.product_id == matches.c.id)
    return db.scalar(query.where(visible_variants).limit(1)) is not None


@router.post("/search-misses", status_code=204, dependencies=[Depends(require_origin)])
def count_miss(searched: Searched, request: Request, db: Database) -> None:
    """The page asks after a search came back empty. The answer never tells."""
    agent = request.headers.get("user-agent", "")
    if not agent or popularity.bots.search(agent) or holds_private(searched.q):
        return
    typed = unicodedata.normalize("NFC", searched.q).lower()
    spelling = " ".join(re.findall(r"[^\W_]+", typed))
    if holds_private(spelling):
        return
    words = fold(spelling)
    # The words alone: filters that hide every product make no miss.
    if not words or len(words.split()) > most_words or finds(db, words):
        return
    today = datetime.now(local_time).date()
    of_today = (
        select(func.count()).select_from(SearchMiss).where(SearchMiss.day == today)
    )
    if (
        db.get(SearchMiss, (today, words)) is None
        and (db.scalar(of_today) or 0) >= new_each_day
    ):
        return
    # Once for each address, words and day, so that reloading adds nothing.
    visit = blake2b(
        f"{client_address(request)} search {words}".encode(),
        key=popularity.visit_key,
        digest_size=16,
    ).digest()
    if not popularity.first_visit(visit, today):
        return
    db.execute(
        insert(SearchMiss)
        .values(day=today, words=words, spelling=spelling, times=1)
        .on_conflict_do_update(
            index_elements=[SearchMiss.day, SearchMiss.words],
            set_={"times": SearchMiss.times + 1},
        )
    )
    db.commit()


@router.get("/admin/search-misses", dependencies=[Depends(administrator)])
def missed(
    db: Database, response: Response, days: Literal["30", "90"] = "30"
) -> list[Miss]:
    """What was searched twice or more and still finds nothing, most often first."""
    response.headers["Cache-Control"] = "no-store"
    first = database_time(db).astimezone(local_time).date() - timedelta(
        days=int(days) - 1
    )
    times = func.sum(SearchMiss.times)
    last = func.max(SearchMiss.day)
    query = (
        select(
            SearchMiss.words,
            func.array_agg(
                aggregate_order_by(SearchMiss.spelling, SearchMiss.day.asc())
            )[1],
            times,
            last,
        )
        .where(SearchMiss.day >= first)
        .group_by(SearchMiss.words)
        # A reload does not count, so one search alone is never shown. One person who
        # searches on two days is: nothing is kept that could tell.
        .having(times >= 2)
        .order_by(times.desc(), last.desc(), SearchMiss.words)
    )
    shown: list[Miss] = []
    for words, spelling, count, day in db.execute(query).all():
        # shortcut: one search for each phrase until the list is full, join them in SQL
        # if the page gets slow.
        if not finds(db, words):
            shown.append(Miss(words=spelling, times=count, last=day))
            if len(shown) == list_length:
                break
    return shown


def drop_old_misses(engine: Engine) -> None:
    with Session(engine) as db, db.begin():
        today = database_time(db).astimezone(local_time).date()
        oldest = today - timedelta(days=kept_days - 1)
        db.execute(delete(SearchMiss).where(SearchMiss.day < oldest))
