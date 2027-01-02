"""Identify a product from a photo without storing it on the shop server."""

import base64
import logging
import os
from typing import Literal

import anthropic
from anyio import CancelScope
from anyio.lowlevel import checkpoint_if_cancelled
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import aliased
from starlette.concurrency import run_in_threadpool

from tori.accents import fold, folded
from tori.assistant_ai import MODEL, provider, round_cost
from tori.assistant_budget import reserve, settle
from tori.auth import client_address, rate_limit, require_origin
from tori.db import Database, LongDatabase
from tori.models import Product, ProductTranslation, Variant
from tori.product_photos import reencode_chat_photo

logger = logging.getLogger(__name__)
router = APIRouter(dependencies=[Depends(require_origin)])

MAX_BYTES = 4 * 1024 * 1024
# Booked for a call whose real cost is unknown, in billionths of a dollar: 0.2 US cents.
SCAN_COST = 2_000_000


class ScanResult(BaseModel):
    found: bool
    slug: str | None = None
    section: Literal["bikes", "gear"] | None = None
    name: str | None = None
    message: str | None = None


def _lookup(db: Database, term: str, locale: Literal["vi", "en"]) -> ScanResult:
    """Search by barcode first, then SKU, then name — only active products."""
    if not term:
        return ScanResult(found=False, message="unreadable")
    vi = aliased(ProductTranslation)
    en = aliased(ProductTranslation)
    base = (
        select(Product.slug, Product.kind, vi.name.label("vi"), en.name.label("en"))
        .join(Variant, Variant.product_id == Product.id)
        .outerjoin(vi, (vi.product_id == Product.id) & (vi.locale == "vi"))
        .outerjoin(en, (en.product_id == Product.id) & (en.locale == "en"))
        .where(Product.lifecycle == "active", Variant.archived.is_(False))
    )
    row = db.execute(base.where(Variant.barcode == term).limit(1)).first()
    if row is None:
        row = db.execute(
            base.where(func.lower(Variant.sku) == term.lower()).limit(1)
        ).first()
    name = fold(term)
    if row is None and name:
        matches = db.execute(
            base.where(
                folded(vi.name.expression).contains(name, autoescape=True)
                | folded(en.name.expression).contains(name, autoescape=True)
            )
            .distinct()
            .limit(2)
        ).all()
        if len(matches) == 1:
            row = matches[0]
    if row is None:
        return ScanResult(found=False, message="not_found")
    return ScanResult(
        found=True,
        slug=row.slug,
        section="bikes" if row.kind == "bike" else "gear",
        name=(row.vi or row.en) if locale == "vi" else (row.en or row.vi),
    )


@router.post("/scan-label", max_body_size=MAX_BYTES + 1024)
async def scan_label(
    request: Request, db: LongDatabase, locale: Literal["vi", "en"] = "vi"
) -> ScanResult:
    """Read a product label from a photo and find the product."""
    media_type = request.headers.get("content-type", "")
    if media_type not in ("image/jpeg", "image/png"):
        raise HTTPException(422, detail={"code": "unsupported_format"})

    key = os.environ.get("ANTHROPIC_API_KEY")
    if not key or not key.strip():
        raise HTTPException(503, detail={"code": "ai_unavailable"})

    await run_in_threadpool(rate_limit, db, request, chat=True)
    with CancelScope(shield=True):
        reservation = await run_in_threadpool(
            reserve, None, client_address(request), SCAN_COST, customer_assistant=False
        )
    if isinstance(reservation, str):
        raise HTTPException(503, detail={"code": "ai_unavailable"})

    cost = 0
    provider_called = False
    try:
        body = bytearray()
        async for chunk in request.stream():
            if len(body) + len(chunk) > MAX_BYTES:
                raise HTTPException(413, detail={"code": "file_too_large"})
            body.extend(chunk)

        try:
            photo = await run_in_threadpool(reencode_chat_photo, bytes(body))
        except HTTPException as error:
            if error.status_code == 503:
                raise HTTPException(503, detail={"code": "ai_unavailable"}) from error
            if error.status_code in (415, 422):
                raise HTTPException(
                    422, detail={"code": "unsupported_format"}
                ) from error
            raise

        image_b64 = base64.standard_b64encode(photo).decode()
        prompt = (
            "Read the product label in this photo. "
            "Return ONLY the barcode number, SKU code, or model name you can read. "
            "If you see multiple, return the most specific one "
            "(barcode first, then SKU, then model name). "
            "Return just the code/name, nothing else. "
            "If you cannot read any label, barcode or product identifier, "
            "reply with exactly: UNREADABLE"
        )
        async with provider(key) as client:
            await checkpoint_if_cancelled()
            provider_called = True
            cost = SCAN_COST  # Unless the reply tells less.
            response = await client.messages.create(
                model=MODEL,
                max_tokens=200,
                messages=[
                    {
                        "role": "user",
                        "content": [
                            {
                                "type": "image",
                                "source": {
                                    "type": "base64",
                                    "media_type": "image/jpeg",
                                    "data": image_b64,
                                },
                            },
                            {"type": "text", "text": prompt},
                        ],
                    }
                ],
            )
            cost = round_cost(response.usage)
    except anthropic.APIError as error:
        raise HTTPException(503, detail={"code": "ai_unavailable"}) from error
    finally:
        with CancelScope(shield=True):
            try:
                await run_in_threadpool(
                    settle, reservation, cost, return_address_turn=not provider_called
                )
            except SQLAlchemyError:
                logger.warning(
                    "Label scan settlement failed for day %s", reservation.day
                )

    first = response.content[0] if response.content else None
    text = first.text.strip() if first and hasattr(first, "text") else ""
    if not text or text == "UNREADABLE":
        return ScanResult(found=False, message="unreadable")

    return await run_in_threadpool(_lookup, db, text, locale)
