"""Product page views per day, and the score of the popular sort.

The score stays on the server: no answer to a customer holds it or its parts.
"""

import os
import re
import secrets
from datetime import date, datetime, time, timedelta
from hashlib import blake2b
from threading import Lock

from fastapi import APIRouter, Depends, Request
from sqlalchemy import (
    DateTime,
    Subquery,
    cast,
    exists,
    func,
    literal,
    or_,
    select,
    union_all,
)
from sqlalchemy.dialects.postgresql import insert

from tori.account_mail import by_demo_customer
from tori.auth import client_address, require_origin
from tori.db import Database
from tori.models import (
    CaptureDecision,
    Order,
    OrderLine,
    OrderUnit,
    Product,
    ProductView,
    ReturnClaim,
    Variant,
)
from tori.rates import local_time

router = APIRouter()
recent_days = 30
bots = re.compile(
    r"bot|crawl|spider|slurp|headless|preview|lighthouse|facebookexternalhit"
    r"|^(curl|wget|python|go-http|java|okhttp|node|axios|scrapy)\b",
    re.IGNORECASE,
)

# Who saw what today: digests under a key that never leaves the memory.
# shortcut: counted per API process, use a shared store once the API runs more than one.
visit_key = secrets.token_bytes(32)
visits: set[bytes] = set()
visits_day = date.min
visits_lock = Lock()
# Past this the day counts no new views, so a flood can't fill the memory.
max_visits = 100_000


def first_visit(visit: bytes, today: date) -> bool:
    global visits_day
    with visits_lock:
        # Not !=: a request from just before midnight must not bring the old day back.
        if today > visits_day:
            visits.clear()
            visits_day = today
        if visit in visits or len(visits) >= max_visits:
            return False
        visits.add(visit)
        return True


@router.post(
    "/products/{slug}/view", status_code=204, dependencies=[Depends(require_origin)]
)
def count_view(slug: str, request: Request, db: Database) -> None:
    """One view for each address, product and day. The answer never tells."""
    agent = request.headers.get("user-agent", "")
    if not agent or bots.search(agent):
        return
    visit = blake2b(
        f"{client_address(request)} {slug}".encode(), key=visit_key, digest_size=16
    ).digest()
    today = datetime.now(local_time).date()
    if not first_visit(visit, today):
        return
    counted = False
    try:
        product_id = db.scalar(
            insert(ProductView)
            .from_select(
                ["day", "product_id", "demo", "views"],
                select(
                    literal(today),
                    Product.id,
                    literal(False),
                    literal(1),
                ).where(Product.slug == slug, Product.lifecycle == "active"),
            )
            .on_conflict_do_update(
                index_elements=[
                    ProductView.day,
                    ProductView.product_id,
                    ProductView.demo,
                ],
                set_={"views": ProductView.views + 1},
            )
            .returning(ProductView.product_id)
        )
        db.commit()
        counted = product_id is not None
    finally:
        # Also after an error: what did not count takes no room among the visits.
        if not counted:
            with visits_lock:
                visits.discard(visit)


def demo_shop() -> bool:
    """The whole shop is a demonstration, so simulated people rank its goods too."""
    return os.environ.get("TORI_DEMO_SHOP") == "1"


def popularity() -> Subquery:
    """Views and paid orders of the last days, one row for each product with any."""
    demo = demo_shop()
    first = datetime.now(local_time).date() - timedelta(days=recent_days - 1)
    returned = exists().where(ReturnClaim.unit_id == OrderUnit.id)
    ordered = (
        select(Variant.product_id, OrderLine.order_id)
        .join(OrderLine, OrderLine.variant_id == Variant.id)
        .join(Order, Order.id == OrderLine.order_id)
        .join(CaptureDecision, CaptureDecision.order_id == Order.id)
        .join(OrderUnit, OrderUnit.line_id == OrderLine.id)
        .where(
            CaptureDecision.outcome == "sale",
            cast(Order.snapshot["reserved_at"].astext, DateTime(timezone=True))
            >= datetime.combine(first, time(), local_time),
            # Paying and cancelling is free, so an item that never left gives no point.
            or_(OrderUnit.disposition == "active", returned),
            literal(demo) | ~by_demo_customer(),
        )
        .distinct()
        .subquery()
    )
    parts = union_all(
        select(ProductView.product_id, ProductView.views.label("points")).where(
            ProductView.day >= first, literal(demo) | ~ProductView.demo
        ),
        select(ordered.c.product_id, literal(1)),
    ).subquery()
    return (
        select(parts.c.product_id, func.sum(parts.c.points).label("score"))
        .group_by(parts.c.product_id)
        .subquery()
    )
