"""Identify a product from a photo of its label or barcode.

The customer takes a photo, the server sends it to Claude vision to read
any barcode, SKU or model name, then looks up the product. The photo is
never stored.
"""

import base64
import logging
import os

import anthropic
from fastapi import APIRouter, Depends, HTTPException, Request, UploadFile
from pydantic import BaseModel
from sqlalchemy import func, or_, select
from sqlalchemy.orm import aliased

from tori.assistant_ai import MODEL, provider
from tori.auth import require_origin
from tori.accents import fold, folded
from tori.db import Database
from tori.models import Product, ProductTranslation, Variant

logger = logging.getLogger(__name__)
router = APIRouter(dependencies=[Depends(require_origin)])

MAX_BYTES = 8 * 1024 * 1024  # 8 MiB


class ScanResult(BaseModel):
    found: bool
    slug: str | None = None
    name: str | None = None
    message: str | None = None


@router.post("/scan-label")
async def scan_label(file: UploadFile, request: Request, db: Database) -> ScanResult:
    """Read a product label from a photo and find the product."""
    if file.content_type not in ("image/jpeg", "image/png"):
        raise HTTPException(422, detail={"code": "unsupported_format"})
    data = await file.read()
    if len(data) > MAX_BYTES:
        raise HTTPException(422, detail={"code": "file_too_large"})

    key = os.environ.get("ANTHROPIC_API_KEY")
    if not key:
        raise HTTPException(503, detail={"code": "ai_unavailable"})

    # Ask Claude to read the label.
    image_b64 = base64.standard_b64encode(data).decode()
    media_type = file.content_type or "image/jpeg"

    prompt = (
        "Read the product label in this photo. "
        "Return ONLY the barcode number, SKU code, or model name you can read. "
        "If you see multiple, return the most specific one (barcode first, then SKU, then model name). "
        "Return just the code/name, nothing else. "
        "If you cannot read any label, barcode or product identifier, reply with exactly: UNREADABLE"
    )
    async with provider(key) as client:
        try:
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
        except (anthropic.APITimeoutError, anthropic.APIConnectionError):
            raise HTTPException(503, detail={"code": "ai_unavailable"})

    first = response.content[0] if response.content else None
    text = first.text.strip() if first and hasattr(first, "text") else ""
    if not text or text == "UNREADABLE":
        return ScanResult(found=False, message="unreadable")

    # Look up the product by barcode, SKU or name.
    with db.begin():
        vi = aliased(ProductTranslation)
        en = aliased(ProductTranslation)
        term = text.strip()
        row = db.execute(
            select(Product.slug, vi.name, en.name)
            .join(Variant, Variant.product_id == Product.id)
            .outerjoin(vi, (vi.product_id == Product.id) & (vi.locale == "vi"))
            .outerjoin(en, (en.product_id == Product.id) & (en.locale == "en"))
            .where(
                or_(
                    func.coalesce(Variant.barcode, "") == term,
                    func.lower(Variant.sku) == term.lower(),
                    folded(vi.name.expression).contains(fold(term), autoescape=True),
                    folded(en.name.expression).contains(fold(term), autoescape=True),
                )
            )
            .limit(1)
        ).first()

    if row is None:
        return ScanResult(found=False, message="not_found")
    slug, name_vi, name_en = row
    return ScanResult(found=True, slug=slug, name=name_vi or name_en)
