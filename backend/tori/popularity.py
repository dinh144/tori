"""Product page views per day, and the score of the popular sort.

The score stays on the server: no answer to a customer holds it or its parts.
"""

import re
import secrets
from datetime import datetime, time, timedelta
from hashlib import blake2b
from threading import Lock

from fastapi import APIRouter, Depends, Request
from sqlalchemy import DateTime, Subquery, cast, func, literal, select, union_all
from sqlalchemy.dialects.postgresql import insert

from tori.auth import client_address, half_hour, require_origin
from tori.db import Database
from tori.models import (
    CaptureDecision,
    Order,
    OrderLine,
    Product,
    ProductView,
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

# Who saw what in this half hour: digests under a key that never leaves the memory.
# shortcut: counted per API process, use a shared store once the API runs more than one.
visit_key = secrets.token_bytes(32)
visits: set[bytes] = set()
visits_since = half_hour()
visits_lock = Lock()
# Past this the half hour counts no new views, so a flood can't fill the memory.
max_visits = 100_000


def first_visit(visit: bytes) -> bool:
    global visits_since
    window = half_hour()
    with visits_lock:
        if window != visits_since:
            visits.clear()
            visits_since = window
        if visit in visits or len(visits) >= max_visits:
            return False
        visits.add(visit)
        return True


@router.post(
    "/products/{slug}/view", status_code=204, dependencies=[Depends(require_origin)]
)
def count_view(slug: str, request: Request, db: Database) -> None:
    """One view for each address, product and half hour. The answer never tells."""
    agent = request.headers.get("user-agent", "")
    if not agent or bots.search(agent):
        return
    visit = blake2b(
        f"{client_address(request)} {slug}".encode(), key=visit_key, digest_size=16
    ).digest()
    if not first_visit(visit):
        return
    counted = False
    try:
        product_id = db.scalar(
            insert(ProductView)
            .from_select(
                ["day", "product_id", "demo", "views"],
                select(
                    literal(datetime.now(local_time).date()),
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


def popularity() -> Subquery:
    """Views and paid orders of the last days, one row for each product with any."""
    first = datetime.now(local_time).date() - timedelta(days=recent_days - 1)
    ordered = (
        select(Variant.product_id, OrderLine.order_id)
        .join(OrderLine, OrderLine.variant_id == Variant.id)
        .join(Order, Order.id == OrderLine.order_id)
        .join(CaptureDecision, CaptureDecision.order_id == Order.id)
        .where(
            CaptureDecision.outcome == "sale",
            cast(Order.snapshot["reserved_at"].astext, DateTime(timezone=True))
            >= datetime.combine(first, time(), local_time),
        )
        .distinct()
        .subquery()
    )
    parts = union_all(
        select(ProductView.product_id, ProductView.views.label("points")).where(
            ProductView.day >= first
        ),
        select(ordered.c.product_id, literal(1)),
    ).subquery()
    return (
        select(parts.c.product_id, func.sum(parts.c.points).label("score"))
        .group_by(parts.c.product_id)
        .subquery()
    )
