"""Identify a product from a photo of its label or barcode.

The customer takes a photo, the server sends it to Claude vision to read
any barcode, SKU or model name, then looks up the product. The photo is
never stored.
"""

import base64
import logging
import os

import anthropic
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import aliased
from starlette.concurrency import run_in_threadpool

from tori.accents import fold, folded
from tori.assistant_ai import MODEL, provider
from tori.assistant_budget import reserve, settle
from tori.auth import client_address, rate_limit, require_origin
from tori.db import Database
from tori.models import Product, ProductTranslation, Variant
from tori.product_photos import reencode_chat_photo

logger = logging.getLogger(__name__)
router = APIRouter(dependencies=[Depends(require_origin)])

MAX_BYTES = 4 * 1024 * 1024
# Vision calls cost roughly this many input tokens.
SCAN_COST = 2_000_000


class ScanResult(BaseModel):
    found: bool
    slug: str | None = None
    name: str | None = None
    message: str | None = None


def _lookup(db: Database, term: str) -> ScanResult:
    """Search by barcode first, then SKU, then name — only active products."""
    if not term:
        return ScanResult(found=False, message="unreadable")
    vi = aliased(ProductTranslation)
    en = aliased(ProductTranslation)
    base = (
        select(Product.slug, vi.name.label("vi"), en.name.label("en"))
        .join(Variant, Variant.product_id == Product.id)
        .outerjoin(vi, (vi.product_id == Product.id) & (vi.locale == "vi"))
        .outerjoin(en, (en.product_id == Product.id) & (en.locale == "en"))
        .where(Product.lifecycle == "active")
    )
    # Prioritised: exact barcode, exact SKU, then name substring.
    for where in (
        Variant.barcode == term,
        Variant.sku.ilike(term),
        folded(vi.name.expression).contains(fold(term), autoescape=True)
        if fold(term)
        else None,
        folded(en.name.expression).contains(fold(term), autoescape=True)
        if fold(term)
        else None,
    ):
        if where is None:
            continue
        row = db.execute(base.where(where).limit(1)).first()
        if row is not None:
            return ScanResult(found=True, slug=row.slug, name=row.vi or row.en)
    return ScanResult(found=False, message="not_found")


@router.post("/scan-label", max_body_size=MAX_BYTES + 1024)
async def scan_label(request: Request, db: Database) -> ScanResult:
    """Read a product label from a photo and find the product."""
    media_type = request.headers.get("content-type", "")
    if media_type not in ("image/jpeg", "image/png"):
        raise HTTPException(422, detail={"code": "unsupported_format"})

    # Rate-limit and budget before reading the body.
    await run_in_threadpool(rate_limit, db, request, chat=True)
    address = client_address(request)
    reservation = await run_in_threadpool(reserve, None, address, SCAN_COST)
    if isinstance(reservation, str):
        raise HTTPException(503, detail={"code": "ai_unavailable"})

    body = bytearray()
    async for chunk in request.stream():
        if len(body) + len(chunk) > MAX_BYTES:
            settle(reservation, 0)
            raise HTTPException(413, detail={"code": "file_too_large"})
        body.extend(chunk)

    # Validate the image bytes.
    try:
        photo = await run_in_threadpool(reencode_chat_photo, bytes(body))
    except (ValueError, OSError):
        settle(reservation, 0)
        raise HTTPException(422, detail={"code": "unsupported_format"})

    key = os.environ.get("ANTHROPIC_API_KEY")
    if not key:
        settle(reservation, 0)
        raise HTTPException(503, detail={"code": "ai_unavailable"})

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
    try:
        async with provider(key) as client:
            response = await client.messages.create(
                model=MODEL,
                max_tokens=200,
                messages=[
                    {  # type: ignore[list-item, misc]
                        "role": "user",
                        "content": [
                            {
                                "type": "image",
                                "source": {
                                    "type": "base64",
                                    "media_type": media_type,
                                    "data": image_b64,
                                },
                            },
                            {"type": "text", "text": prompt},
                        ],
                    }
                ],
            )
    except anthropic.APIError:
        settle(reservation, 0)
        raise HTTPException(503, detail={"code": "ai_unavailable"})

    cost = (response.usage.input_tokens + response.usage.output_tokens) * 1000
    settle(reservation, cost)

    first = response.content[0] if response.content else None
    text = first.text.strip() if first and hasattr(first, "text") else ""
    if not text or text == "UNREADABLE":
        return ScanResult(found=False, message="unreadable")

    return await run_in_threadpool(_lookup, db, text)
