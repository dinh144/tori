"""The name and phone a customer keeps on the account. Orders hold their own copy."""

from fastapi import APIRouter, Request
from pydantic import BaseModel, ConfigDict, Field, field_validator

from tori.checkout import cash_phone
from tori.db import Database
from tori.order_access import customer, mutation

router = APIRouter()


class CustomerProfile(BaseModel):
    model_config = ConfigDict(from_attributes=True, extra="forbid")

    display_name: str | None = Field(max_length=150)
    phone: str | None = Field(max_length=40)

    @field_validator("display_name", "phone")
    @classmethod
    def optional_text(cls, value: str | None) -> str | None:
        if value is not None and "\x00" in value:
            raise ValueError("Text cannot contain NUL")
        return value and (value.strip() or None)

    @field_validator("phone")
    @classmethod
    def reachable(cls, value: str | None) -> str | None:
        if value is not None and cash_phone(value) is None:
            raise ValueError("Enter one phone number")
        return value


@router.get("/me/profile")
def read_profile(request: Request, db: Database) -> CustomerProfile:
    with db.begin():
        return CustomerProfile.model_validate(customer(request, db))


@router.put("/me/profile", dependencies=mutation)
def update_profile(
    data: CustomerProfile, request: Request, db: Database
) -> CustomerProfile:
    with db.begin():
        user = customer(request, db)
        user.display_name, user.phone = data.display_name, data.phone
        return data
