"""Requests for one mail when a sold-out version can be bought again."""

from datetime import timedelta
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy import Engine, Select, delete, func, or_, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from tori.account import Mailbox, TokenBody, invalid_proof, lock_proof
from tori.account_export import own_stock_alerts
from tori.account_mail import (
    Locale,
    end_stock_alerts,
    product_path,
    queue_proof,
    recipient_allowed,
)
from tori.address import normalize_email
from tori.auth import rate_limit, require_origin, token_hash
from tori.availability import priced_variant, variants_in_stock
from tori.checkout import lock_login_user
from tori.db import Database
from tori.models import (
    MailProof,
    MailProofToken,
    Product,
    ProductTranslation,
    StockAlert,
    Variant,
)
from tori.order_access import customer
from tori.rates import database_time, day_end

router = APIRouter()
mutation = [Depends(require_origin)]
max_alerts = 20
# The product page and the privacy page name it.
alert_lifetime = timedelta(days=180)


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
    """Without a price a version cannot come back into sale, so it takes no requests."""
    found = db.execute(
        select(Variant.id, Variant.id.in_(variants_in_stock()))
        .join(Product, Product.id == Variant.product_id)
        .where(Variant.sku == sku, priced_variant())
    ).one_or_none()
    if found is None:
        raise HTTPException(404, detail={"code": "variant_not_found"})
    variant_id, in_stock = found
    if in_stock:
        raise HTTPException(409, detail={"code": "in_stock"})
    return variant_id


def add_alert(db: Session, proof: MailProof, locale: Locale) -> UUID:
    """The request of this proven address; a second one leaves the first as it is."""
    mine = StockAlert.email == proof.email
    # shortcut: links confirmed at the same moment can pass the limit by a few, lock the
    # address when that matters
    others = db.scalars(
        select(func.count()).where(mine, StockAlert.variant_id != proof.variant_id)
    ).one()
    if others >= max_alerts:
        raise HTTPException(409, detail={"code": "stock_alert_limit"})
    alert = None
    while alert is None:
        db.execute(
            insert(StockAlert)
            .values(
                email=proof.email,
                variant_id=proof.variant_id,
                proof_id=proof.id,
                locale=locale,
            )
            .on_conflict_do_nothing()
        )
        # A cancel of the first request deletes its proof: with that row locked it waits,
        # and if it was faster, this request takes the free place.
        alert = db.scalar(
            select(StockAlert)
            .join(MailProof, MailProof.id == StockAlert.proof_id)
            .where(mine, StockAlert.variant_id == proof.variant_id)
            .with_for_update(of=MailProof)
        )
    if alert.proof_id != proof.id:
        # The first proof carries the request, which starts its time again; the new link
        # cancels it as well.
        db.execute(
            update(MailProof)
            .where(MailProof.id == alert.proof_id)
            .values(used_at=proof.used_at)
        )
        db.execute(
            update(MailProofToken)
            .where(MailProofToken.proof_id == proof.id)
            .values(proof_id=alert.proof_id)
        )
        db.execute(delete(MailProof).where(MailProof.id == proof.id))
    return alert.id


def drop_past_alerts(engine: Engine) -> None:
    """Links that nobody confirmed in time, and requests that waited long enough."""
    now = func.clock_timestamp()
    with Session(engine) as db, db.begin():
        db.execute(
            delete(MailProof).where(
                MailProof.purpose == "stock_alert",
                or_(
                    MailProof.used_at.is_(None) & (MailProof.expires_at <= now),
                    MailProof.used_at <= now - alert_lifetime,
                ),
            )
        )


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
        now = database_time(db)
        # The account has proven the address, so no mail goes out for this one.
        proof = MailProof(
            purpose="stock_alert",
            email=normalize_email(user.email),
            variant_id=variant_id,
            expires_at=now,
            used_at=now,
        )
        db.add(proof)
        db.flush()
        add_alert(db, proof, data.locale)
    return Response(status_code=204)


@router.delete("/me/stock-alerts/{alert_id}", status_code=204, dependencies=mutation)
def cancel(alert_id: UUID, request: Request, db: Database) -> Response:
    with db.begin():
        user = customer(request, db)
        end_stock_alerts(db, (StockAlert.id == alert_id) & own_stock_alerts(user))
    return Response(status_code=204)


@router.post("/stock-alerts", status_code=202, dependencies=mutation)
def ask_as_guest(data: GuestAlert, request: Request, db: Database) -> dict[str, bool]:
    rate_limit(db, request, account=data.email)
    with db.begin():
        variant_id = sold_out_variant(db, data.sku)
        # The same answer, whether a mail goes out or not. One open link is enough, and
        # what strangers ask for never uses up the mail an address needs for its orders.
        db.execute(select(func.pg_advisory_xact_lock(15027, func.hashtext(data.email))))
        now = database_time(db)
        link = select(MailProof.id).where(
            MailProof.purpose == "stock_alert",
            MailProof.email == data.email,
            MailProof.variant_id == variant_id,
            MailProof.used_at.is_(None),
            MailProof.expires_at > now,
        )
        if db.scalar(link.limit(1)) is None and recipient_allowed(
            db, data.email, "stock_ask", day_end(now)
        ):
            queue_proof(db, "stock_alert", data.email, variant_id=variant_id)
    return {"accepted": True}


def linked(data: TokenBody) -> Select[UUID]:
    return select(MailProofToken.proof_id).where(
        MailProofToken.token_hash == token_hash(data.token.get_secret_value())
    )


@router.post("/stock-alerts/confirm", dependencies=mutation)
def confirm(data: AlertProof, request: Request, db: Database) -> AlertView:
    rate_limit(db, request)
    with db.begin():
        try:
            proof = lock_proof(db, data, "stock_alert")
        except HTTPException:
            # Only the link itself tells this, so it says nothing about an address.
            if db.scalar(
                select(StockAlert.id).where(StockAlert.proof_id.in_(linked(data)))
            ):
                raise HTTPException(409, detail={"code": "stock_alert_on"}) from None
            raise
        if proof.variant_id is None:
            raise invalid_proof()
        proof.used_at = database_time(db)
        alert_id = add_alert(db, proof, data.locale)
        return views(select(StockAlert.id).where(StockAlert.id == alert_id), db)[0]


@router.post("/stock-alerts/cancel", status_code=204, dependencies=mutation)
def cancel_by_link(data: TokenBody, request: Request, db: Database) -> Response:
    """The link of the confirmation mail, before and after it is confirmed."""
    rate_limit(db, request)
    with db.begin():
        # A second look: a confirmation at the same moment can move the link to the
        # request that was there first.
        for _ in range(2):
            ended = db.scalar(
                delete(MailProof)
                .where(
                    MailProof.purpose == "stock_alert", MailProof.id.in_(linked(data))
                )
                .returning(MailProof.id)
            )
            if ended is not None:
                return Response(status_code=204)
        raise invalid_proof()
