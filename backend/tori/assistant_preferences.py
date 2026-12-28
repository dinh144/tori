"""The height and the budget that a customer lets the assistant remember."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import Field, StrictInt
from sqlalchemy.orm import Session

from tori.after_sale import customer
from tori.assistant import Input
from tori.db import Database
from tori.fulfilment import mutation
from tori.models import AssistantPreference

router = APIRouter()


class Remembered(Input):
    on: bool
    height_cm: Annotated[StrictInt, Field(ge=100, le=250)] | None = None
    budget_vnd: Annotated[StrictInt, Field(ge=100_000, le=1_000_000_000)] | None = None


def saved(db: Session, user_id: UUID | None) -> AssistantPreference | None:
    """Nothing for a guest, and nothing while the switch is off."""
    return db.get(AssistantPreference, user_id) if user_id else None


def _shown(row: AssistantPreference | None) -> Remembered:
    if row is None:
        return Remembered(on=False)
    return Remembered(on=True, height_cm=row.height_cm, budget_vnd=row.budget_vnd)


@router.get("/me/assistant")
def remembered(request: Request, response: Response, db: Database) -> Remembered:
    response.headers["Cache-Control"] = "no-store"
    with db.begin():
        return _shown(saved(db, customer(request, db).id))


@router.put("/me/assistant", dependencies=mutation)
def remember_these(data: Remembered, request: Request, db: Database) -> Remembered:
    """{"on": true} alone turns it on; numbers are taken only while it is on."""
    numbers = data.model_fields_set - {"on"}
    with db.begin():
        user_id = customer(request, db).id  # Locks the account: one change at a time.
        row = saved(db, user_id)
        if not data.on:
            if row:
                db.delete(row)
            return _shown(None)
        if row is None:
            if numbers:  # Turned off elsewhere: a page left open must not undo that.
                raise HTTPException(409, detail={"code": "memory_off"})
            row = AssistantPreference(user_id=user_id)
            db.add(row)
        for name in numbers:
            setattr(row, name, getattr(data, name))
        return _shown(row)
