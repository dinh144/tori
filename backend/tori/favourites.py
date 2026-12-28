"""Products that a customer keeps to come back to."""

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi import Path as PathParameter
from pydantic import BaseModel
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from tori.auth import require_origin
from tori.catalogue import BikeCard, Language, list_catalogue
from tori.checkout import conflict, lock_login_user
from tori.db import Database
from tori.models import Favourite, Product, ProductTranslation, User
from tori.order_access import customer

router = APIRouter()
write = [Depends(require_origin)]
most = 100
Slug = Annotated[str, PathParameter(max_length=180, pattern=r"^[^\x00]*$")]


class Saved(BaseModel):
    # Staff have no favourites, and no hearts.
    customer: bool
    slugs: list[str]


class Gone(BaseModel):
    slug: str
    name: str


class Favourites(BaseModel):
    cards: list[BikeCard]
    gone: list[Gone]


def signed_in(request: Request, response: Response, db: Session) -> User | None:
    """None for a guest or an ended session: pages with hearts must load for both."""
    response.headers["Cache-Control"] = "no-store"
    try:
        return lock_login_user(request, db, lock=False)
    except HTTPException:
        return None


@router.get("/me/favourites/slugs")
def slugs(request: Request, response: Response, db: Database) -> Saved | None:
    user = signed_in(request, response, db)
    if user is None:
        return None
    if user.role != "customer":
        return Saved(customer=False, slugs=[])
    found = db.scalars(
        select(Product.slug)
        .join(Favourite, Favourite.product_id == Product.id)
        .where(Favourite.user_id == user.id)
    )
    return Saved(customer=True, slugs=list(found))


@router.get("/me/favourites")
def favourites(
    request: Request, response: Response, db: Database, locale: Language = "vi"
) -> Favourites | None:
    """The newest first. What is not on sale keeps its name, to be removed."""
    user = signed_in(request, response, db)
    if user is None or user.role != "customer":
        return None
    saved = db.execute(
        select(Product.slug, ProductTranslation.name)
        .join(Favourite, Favourite.product_id == Product.id)
        .outerjoin(
            ProductTranslation,
            (ProductTranslation.product_id == Product.id)
            & (ProductTranslation.locale == locale),
        )
        .where(Favourite.user_id == user.id)
        .order_by(Favourite.created_at.desc(), Product.slug)
    ).all()
    cards = {
        card.slug: card
        for card in list_catalogue(
            db, locale, slugs=[slug for slug, _ in saved], limit=most
        )
    }
    return Favourites(
        cards=[cards[slug] for slug, _ in saved if slug in cards],
        gone=[
            Gone(slug=slug, name=name or slug)
            for slug, name in saved
            if slug not in cards
        ],
    )


@router.put("/me/favourites/{slug}", status_code=204, dependencies=write)
def save(slug: Slug, request: Request, db: Database) -> Response:
    with db.begin():
        user = customer(request, db)  # Locked, so two requests cannot pass the limit.
        product = db.scalar(
            select(Product.id).where(
                Product.slug == slug, Product.lifecycle == "active"
            )
        )
        if product is None:
            raise HTTPException(404, detail={"code": "product_not_found"})
        if db.get(Favourite, (user.id, product)) is None:
            count = select(func.count()).where(Favourite.user_id == user.id)
            if (db.scalar(count) or 0) >= most:
                raise conflict("favourite_limit")
            db.add(Favourite(user_id=user.id, product_id=product))
    return Response(status_code=204)


@router.delete("/me/favourites/{slug}", status_code=204, dependencies=write)
def remove(slug: Slug, request: Request, db: Database) -> Response:
    with db.begin():
        user = customer(request, db)
        product = select(Product.id).where(Product.slug == slug)
        db.execute(
            delete(Favourite).where(
                Favourite.user_id == user.id, Favourite.product_id.in_(product)
            )
        )
    return Response(status_code=204)
