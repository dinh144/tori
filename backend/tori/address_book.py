"""Customer address book routes, isolated per signed-in customer account."""

import json
from datetime import datetime
from functools import cache
from pathlib import Path
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import delete, func, select, update
from sqlalchemy.orm import Session

from tori.auth import require_origin
from tori.checkout import cash_phone
from tori.db import Database
from tori.models import CustomerAddress, DeliveryLocality
from tori.order_access import customer
from tori.rates import database_time

router = APIRouter(prefix="/me/addresses")
mutation = [Depends(require_origin)]
max_addresses = 20
provinces_path = Path(__file__).parents[1] / "data" / "provinces.json"


class AddressInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    label: str | None = Field(default=None, max_length=60)
    recipient_name: str = Field(min_length=1, max_length=150)
    phone: str = Field(min_length=1, max_length=40)
    locality: str = Field(min_length=1, max_length=128)
    ward: str | None = Field(default=None, max_length=150)
    street: str = Field(min_length=1, max_length=400)
    is_default: bool = False

    @field_validator("recipient_name", "phone", "locality", "street")
    @classmethod
    def required_text(cls, value: str) -> str:
        if "\x00" in value:
            raise ValueError("Text cannot contain NUL")
        trimmed = value.strip()
        if not trimmed:
            raise ValueError("Field cannot be blank")
        return trimmed

    @field_validator("phone")
    @classmethod
    def reachable(cls, value: str) -> str:
        if cash_phone(value) is None:
            raise ValueError("Enter one phone number")
        return value

    @field_validator("label", "ward")
    @classmethod
    def optional_text(cls, value: str | None) -> str | None:
        if value is None:
            return None
        if "\x00" in value:
            raise ValueError("Text cannot contain NUL")
        return value.strip() or None


class SavedAddress(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    label: str | None
    recipient_name: str
    phone: str
    locality: str
    ward: str | None
    street: str
    is_default: bool
    created_at: datetime
    updated_at: datetime


@cache
def wards() -> dict[str, list[str]]:
    places = json.loads(provinces_path.read_text(encoding="utf-8"))
    return {place["code"]: place["wards"] for place in places}


def require_place(db: Session, code: str, ward: str | None) -> None:
    found = db.scalar(
        select(DeliveryLocality.code).where(
            DeliveryLocality.code == code, DeliveryLocality.active
        )
    )
    if found is None:
        raise HTTPException(422, detail={"code": "unknown_locality"})
    # An area that the shop added itself has no list of wards.
    if code in wards() and ward not in wards()[code]:
        raise HTTPException(422, detail={"code": "unknown_ward"})


def clear_default(db: Session, user_id: UUID) -> None:
    db.execute(
        update(CustomerAddress)
        .where(CustomerAddress.user_id == user_id, CustomerAddress.is_default)
        .values(is_default=False)
    )
    db.flush()


def owned_address(db: Session, user_id: UUID, address_id: UUID) -> CustomerAddress:
    row = db.scalar(
        select(CustomerAddress)
        .where(CustomerAddress.id == address_id, CustomerAddress.user_id == user_id)
        .with_for_update()
    )
    if row is None:
        raise HTTPException(404, detail={"code": "address_not_found"})
    return row


@router.get("")
def list_addresses(request: Request, db: Database) -> list[SavedAddress]:
    with db.begin():
        user = customer(request, db)
        rows = db.scalars(
            select(CustomerAddress)
            .where(CustomerAddress.user_id == user.id)
            .order_by(
                CustomerAddress.is_default.desc(),
                CustomerAddress.updated_at.desc(),
                CustomerAddress.id,
            )
        )
        return [SavedAddress.model_validate(row) for row in rows]


@router.post("", status_code=201, dependencies=mutation)
def create_address(data: AddressInput, request: Request, db: Database) -> SavedAddress:
    with db.begin():
        user = customer(request, db)
        count = (
            db.scalar(
                select(func.count())
                .select_from(CustomerAddress)
                .where(CustomerAddress.user_id == user.id)
            )
            or 0
        )
        if count >= max_addresses:
            raise HTTPException(409, detail={"code": "address_limit_reached"})
        require_place(db, data.locality, data.ward)
        if data.is_default:
            clear_default(db, user.id)
        now = database_time(db)
        row = CustomerAddress(
            user_id=user.id,
            label=data.label,
            recipient_name=data.recipient_name,
            phone=data.phone,
            locality=data.locality,
            ward=data.ward,
            street=data.street,
            is_default=data.is_default,
            created_at=now,
            updated_at=now,
        )
        db.add(row)
        db.flush()
        return SavedAddress.model_validate(row)


@router.put("/{address_id}", dependencies=mutation)
def update_address(
    address_id: UUID, data: AddressInput, request: Request, db: Database
) -> SavedAddress:
    with db.begin():
        user = customer(request, db)
        row = owned_address(db, user.id, address_id)
        require_place(db, data.locality, data.ward)
        if data.is_default and not row.is_default:
            clear_default(db, user.id)
        row.label = data.label
        row.recipient_name = data.recipient_name
        row.phone = data.phone
        row.locality = data.locality
        row.ward = data.ward
        row.street = data.street
        # A form that does not name it keeps what is stored now.
        if "is_default" in data.model_fields_set:
            row.is_default = data.is_default
        row.updated_at = database_time(db)
        db.flush()
        return SavedAddress.model_validate(row)


@router.post("/{address_id}/default", dependencies=mutation)
def set_default_address(
    address_id: UUID, request: Request, db: Database
) -> SavedAddress:
    with db.begin():
        user = customer(request, db)
        row = owned_address(db, user.id, address_id)
        if not row.is_default:
            clear_default(db, user.id)
            row.is_default = True
            row.updated_at = database_time(db)
            db.flush()
        return SavedAddress.model_validate(row)


@router.delete("/{address_id}", status_code=204, dependencies=mutation)
def delete_address(address_id: UUID, request: Request, db: Database) -> Response:
    with db.begin():
        user = customer(request, db)
        deleted = db.scalar(
            delete(CustomerAddress)
            .where(CustomerAddress.id == address_id, CustomerAddress.user_id == user.id)
            .returning(CustomerAddress.is_default)
        )
        if deleted is None:
            raise HTTPException(404, detail={"code": "address_not_found"})
        # The lock that customer() took on the account keeps a second change waiting.
        if deleted:
            db.execute(
                update(CustomerAddress)
                .where(
                    CustomerAddress.id
                    == select(CustomerAddress.id)
                    .where(CustomerAddress.user_id == user.id)
                    .order_by(CustomerAddress.updated_at.desc(), CustomerAddress.id)
                    .limit(1)
                    .scalar_subquery()
                )
                .values(is_default=True)
            )
    return Response(status_code=204)
