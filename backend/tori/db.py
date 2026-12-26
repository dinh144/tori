import os
from collections.abc import AsyncIterator, Iterator
from functools import cache
from typing import Annotated

from anyio import CapacityLimiter, fail_after
from anyio.lowlevel import RunVar
from fastapi import Depends, HTTPException
from sqlalchemy import MetaData, create_engine
from sqlalchemy.engine import Engine
from sqlalchemy.orm import DeclarativeBase, Session
from starlette.concurrency import run_in_threadpool


class Base(DeclarativeBase):
    metadata = MetaData(
        naming_convention={
            "ix": "ix_%(table_name)s_%(column_0_N_name)s",
            "uq": "uq_%(table_name)s_%(column_0_N_name)s",
            "ck": "ck_%(table_name)s_%(constraint_name)s",
            "fk": "fk_%(table_name)s_%(column_0_N_name)s_%(referred_table_name)s",
            "pk": "pk_%(table_name)s",
        }
    )


def database_engine() -> Engine:
    return engine_for(os.environ["DATABASE_URL"])


@cache
def engine_for(url: str) -> Engine:
    return create_engine(url, pool_pre_ping=True, hide_parameters=True)


# Fewer than the 15 connections of the pool: a request may open a second session, and the
# sweeps, the stock streams, the chat, uploads and exports take no turn.
max_turns = 10
# Seconds. By then the visitor has given up or tries again.
longest_turn_wait = 10.0
turns: RunVar[CapacityLimiter] = RunVar("turns")


def limiter_of(places: RunVar[CapacityLimiter], size: int) -> CapacityLimiter:
    """The one limiter of this event loop."""
    try:
        return places.get()
    except LookupError:
        limiter = CapacityLimiter(size)
        places.set(limiter)
        return limiter


async def db_session() -> AsyncIterator[Session]:
    """A session for one request, which waits here for its turn, not inside a thread.

    Finished requests keep their connection until a thread has checked their answer. When
    every thread waited for a connection, neither side could go on.
    """
    limiter = limiter_of(turns, max_turns)
    try:
        with fail_after(longest_turn_wait):
            await limiter.acquire()
    except TimeoutError:
        raise HTTPException(503, {"code": "busy"}, {"Retry-After": "5"}) from None
    try:
        session = Session(database_engine())
        try:
            yield session
        finally:
            await run_in_threadpool(session.close)
    finally:
        limiter.release()


def long_session() -> Iterator[Session]:
    with Session(database_engine()) as session:
        yield session


# "function": the turn ends before the answer goes out, however slow the visitor's line.
Database = Annotated[Session, Depends(db_session, scope="function")]
# For a request that waits for its visitor while it has the session: uploads and exports.
LongDatabase = Annotated[Session, Depends(long_session)]
