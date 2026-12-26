"""Requests for one mail when a sold-out version can be bought again."""

from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy import Select, delete, func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from tori.account import Mailbox, TokenBody, invalid_proof, lock_proof
from tori.account_export import own_stock_alerts
from tori.account_mail import Locale, product_path, queue_proof, recipient_allowed
from tori.address import normalize_email
from tori.auth import rate_limit, require_origin
from tori.availability import sellable_variant, variants_in_stock
from tori.checkout import lock_login_user
from tori.db import Database
from tori.models import Product, ProductTranslation, StockAlert, Variant
from tori.order_access import customer
from tori.rates import database_time

router = APIRouter()
mutation = [Depends(require_origin)]
max_alerts = 20


class AlertInput(BaseModel):
    sku: str = Field(max_length=200)
    locale: Locale


class GuestAlert(Mailbox):
    sku: str = Field(max_length=200)


class AlertProof(TokenBody):
    locale: Locale


class AlertView(BaseModel):
    id: UUID
    sku: str
    name_vi: str
    name_en: str
    options: dict[str, str]
    # None while the shop does not show the product.
    path: str | None


def views(query: Select[UUID], db: Session) -> list[AlertView]:
    name = (
        select(ProductTranslation.name)
        .where(ProductTranslation.product_id == Product.id)
        .correlate(Product)
    )
    rows = db.execute(
        select(
            StockAlert.id,
            Variant,
            Product,
            name.where(ProductTranslation.locale == "vi").scalar_subquery(),
            name.where(ProductTranslation.locale == "en").scalar_subquery(),
        )
        .join(Variant, Variant.id == StockAlert.variant_id)
        .join(Product, Product.id == Variant.product_id)
        .where(StockAlert.id.in_(query))
        .order_by(StockAlert.created_at.desc(), StockAlert.id)
    )
    return [
        AlertView(
            id=alert_id,
            sku=variant.sku,
            name_vi=vi or variant.sku,
            name_en=en or variant.sku,
            options=variant.options,
            path=product_path(product, variant)
            if product.lifecycle == "active" and not variant.archived
            else None,
        )
        for alert_id, variant, product, vi, en in rows
    ]


def sold_out_variant(db: Session, sku: str) -> int:
    found = db.execute(
        select(Variant.id, Variant.id.in_(variants_in_stock()))
        .join(Product, Product.id == Variant.product_id)
        .where(Variant.sku == sku, sellable_variant())
    ).one_or_none()
    if found is None:
        raise HTTPException(404, detail={"code": "variant_not_found"})
    variant_id, in_stock = found
    if in_stock:
        raise HTTPException(409, detail={"code": "in_stock"})
    return variant_id


def add_alert(db: Session, email: str, variant_id: int, locale: Locale) -> UUID:
    """The request of this proven address; a second one leaves the first as it is."""
    own = select(StockAlert.id).where(
        StockAlert.email == email, StockAlert.variant_id == variant_id
    )
    if (known := db.scalar(own)) is not None:
        return known
    # shortcut: links confirmed at the same moment can pass the limit by a few, lock the
    # address when that matters
    count = db.scalar(
        select(func.count()).select_from(StockAlert).where(StockAlert.email == email)
    )
    if (count or 0) >= max_alerts:
        raise HTTPException(409, detail={"code": "stock_alert_limit"})
    db.execute(
        insert(StockAlert)
        .values(email=email, variant_id=variant_id, locale=locale)
        .on_conflict_do_nothing()
    )
    return db.scalars(own).one()


@router.get("/me/stock-alerts")
def my_alerts(request: Request, db: Database) -> list[AlertView] | None:
    """None for whoever must prove an address first: a guest, or an unproven account."""
    user = lock_login_user(request, db, lock=False)
    if user is None or user.role != "customer" or user.email_verified_at is None:
        return None
    return views(select(StockAlert.id).where(own_stock_alerts(user)), db)


@router.post(
    "/me/stock-alerts",
    status_code=204,
    response_class=Response,
    dependencies=mutation,
)
def ask(data: AlertInput, request: Request, db: Database) -> Response:
    with db.begin():
        user = customer(request, db)
        if user.email_verified_at is None:
            raise HTTPException(403, detail={"code": "email_unverified"})
        variant_id = sold_out_variant(db, data.sku)
        add_alert(db, normalize_email(user.email), variant_id, data.locale)
    return Response(status_code=204)


@router.delete("/me/stock-alerts/{alert_id}", status_code=204, dependencies=mutation)
def cancel(alert_id: UUID, request: Request, db: Database) -> Response:
    with db.begin():
        user = customer(request, db)
        db.execute(
            delete(StockAlert).where(StockAlert.id == alert_id, own_stock_alerts(user))
        )
    return Response(status_code=204)


@router.post("/stock-alerts", status_code=202, dependencies=mutation)
def ask_as_guest(data: GuestAlert, request: Request, db: Database) -> dict[str, bool]:
    rate_limit(db, request, account=data.email)
    with db.begin():
        variant_id = sold_out_variant(db, data.sku)
        # The same answer and the same mail, whoever asked before.
        if recipient_allowed(db, data.email):
            queue_proof(db, "stock_alert", data.email, variant_id=variant_id)
    return {"accepted": True}


@router.post("/stock-alerts/confirm", dependencies=mutation)
def confirm(data: AlertProof, request: Request, db: Database) -> AlertView:
    rate_limit(db, request)
    with db.begin():
        proof = lock_proof(db, data, "stock_alert")
        if proof.variant_id is None:
            raise invalid_proof()
        proof.used_at = database_time(db)
        alert_id = add_alert(
            db, normalize_email(proof.email), proof.variant_id, data.locale
        )
        return views(select(StockAlert.id).where(StockAlert.id == alert_id), db)[0]
