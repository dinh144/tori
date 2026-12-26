"""Admin API for managing at most one official maker video per product."""

import re
from datetime import datetime
from typing import Annotated, Any, Literal, cast
from urllib.parse import parse_qs, urlsplit

from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel, ConfigDict, Field, StringConstraints
from sqlalchemy import select
from sqlalchemy.orm import Session

from tori.admin import Administrator
from tori.admin_audit import AuditField, audit_change, changed, product_names
from tori.auth import require_origin
from tori.db import Database
from tori.models import Product, ProductVideo
from tori.rates import database_time

router = APIRouter()
mutation = [Depends(require_origin)]

Provider = Literal["self", "youtube", "vimeo"]
Title = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)
]
Rights = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=300)
]

SELF_PATH_RE = re.compile(r"^/[A-Za-z0-9/._-]+\.(mp4|webm)$", re.IGNORECASE)
POSTER_PATH_RE = re.compile(r"^/[A-Za-z0-9/._-]+$")
YOUTUBE_HOSTS = {
    "youtube.com",
    "www.youtube.com",
    "m.youtube.com",
    "youtu.be",
    "youtube-nocookie.com",
    "www.youtube-nocookie.com",
}
YOUTUBE_ID_RE = re.compile(r"^[A-Za-z0-9_-]{11}$")
VIMEO_HOSTS = {"vimeo.com", "www.vimeo.com", "player.vimeo.com"}
VIMEO_ID_RE = re.compile(r"^[0-9]{1,20}$")


def parse_video_source(raw: str) -> tuple[Provider, str, str]:
    """Validate and canonicalize an official video source to (provider, source_url, embed_url)."""
    if any(ord(ch) < 32 for ch in raw):
        raise HTTPException(422, detail={"code": "invalid_video_url"})
    value = raw.strip()
    if not value or len(value) > 500:
        raise HTTPException(422, detail={"code": "invalid_video_url"})

    if value.startswith("/"):
        if (
            value.startswith("//")
            or ".." in value
            or "?" in value
            or "#" in value
            or not SELF_PATH_RE.match(value)
        ):
            raise HTTPException(422, detail={"code": "invalid_video_url"})
        return "self", value, value

    try:
        parts = urlsplit(value)
        port = parts.port
    except ValueError as exc:
        raise HTTPException(422, detail={"code": "invalid_video_url"}) from exc
    if (
        parts.scheme != "https"
        or parts.username
        or parts.password
        or port is not None
        or ":" in parts.netloc
    ):
        raise HTTPException(422, detail={"code": "invalid_video_url"})
    host = (parts.hostname or "").lower()

    if host in YOUTUBE_HOSTS:
        vid = _extract_youtube_id(host, parts.path, parts.query)
        if vid is None:
            raise HTTPException(422, detail={"code": "invalid_video_url"})
        return (
            "youtube",
            f"https://www.youtube.com/watch?v={vid}",
            f"https://www.youtube-nocookie.com/embed/{vid}?rel=0",
        )

    if host in VIMEO_HOSTS:
        vid = _extract_vimeo_id(host, parts.path)
        if vid is None:
            raise HTTPException(422, detail={"code": "invalid_video_url"})
        return (
            "vimeo",
            f"https://vimeo.com/{vid}",
            f"https://player.vimeo.com/video/{vid}?dnt=1",
        )

    raise HTTPException(422, detail={"code": "invalid_video_url"})


def _extract_youtube_id(host: str, path: str, query: str) -> str | None:
    candidate: str | None = None
    if host == "youtu.be":
        candidate = path.strip("/")
    elif path == "/watch":
        values = parse_qs(query).get("v")
        candidate = values[0] if values else None
    elif path.startswith(("/embed/", "/shorts/")):
        parts = [segment for segment in path.split("/") if segment]
        candidate = parts[1] if len(parts) == 2 else None
    if candidate and YOUTUBE_ID_RE.match(candidate):
        return candidate
    return None


def _extract_vimeo_id(host: str, path: str) -> str | None:
    parts = [segment for segment in path.split("/") if segment]
    candidate: str | None = None
    if host == "player.vimeo.com":
        if len(parts) == 2 and parts[0] == "video":
            candidate = parts[1]
    elif len(parts) == 1:
        candidate = parts[0]
    if candidate and VIMEO_ID_RE.match(candidate):
        return candidate
    return None


def parse_poster_path(raw: str | None) -> str | None:
    if raw is None:
        return None
    value = raw.strip()
    if not value:
        return None
    if (
        len(value) > 300
        or not value.startswith("/")
        or value.startswith("//")
        or ".." in value
        or not POSTER_PATH_RE.match(value)
    ):
        raise HTTPException(422, detail={"code": "invalid_poster_path"})
    return value


class VideoUpsert(BaseModel):
    model_config = ConfigDict(extra="forbid")

    source_url: str = Field(min_length=1, max_length=500)
    title_vi: Title
    title_en: Title
    rights_record: Rights
    poster_path: str | None = Field(default=None, max_length=300)
    revision: int | None = Field(default=None, ge=1)


class AdminVideoView(BaseModel):
    product_slug: str
    provider: Provider
    source_url: str
    embed_url: str
    title_vi: str
    title_en: str
    poster_path: str | None
    rights_record: str
    revision: int
    updated_at: datetime


def _find_product(db: Session, slug: str, *, lock: bool = False) -> Product:
    stmt = select(Product).where(Product.slug == slug)
    product = db.scalar(stmt.with_for_update() if lock else stmt)
    if product is None:
        raise HTTPException(404, detail={"code": "product_not_found"})
    return product


def _view(slug: str, row: ProductVideo) -> AdminVideoView:
    return AdminVideoView(
        product_slug=slug,
        provider=cast(Provider, row.provider),
        source_url=row.source_url,
        embed_url=row.embed_url,
        title_vi=row.title_vi,
        title_en=row.title_en,
        poster_path=row.poster_path,
        rights_record=row.rights_record,
        revision=row.revision,
        updated_at=row.updated_at,
    )


def logged(row: ProductVideo) -> dict[AuditField, Any]:
    return {
        "video": row.source_url,
        "title_vi": row.title_vi,
        "title_en": row.title_en,
        "poster": row.poster_path,
        "rights": row.rights_record,
    }


@router.get("/admin/products/{slug}/video")
def get_product_video(
    slug: str, db: Database, user: Administrator
) -> AdminVideoView | None:
    product = _find_product(db, slug)
    row = db.get(ProductVideo, product.id)
    if row is None:
        return None
    return _view(product.slug, row)


@router.put("/admin/products/{slug}/video", dependencies=mutation)
def save_product_video(
    slug: str, data: VideoUpsert, db: Database, user: Administrator
) -> AdminVideoView:
    provider, source_url, embed_url = parse_video_source(data.source_url)
    poster_path = parse_poster_path(data.poster_path)
    product = _find_product(db, slug, lock=True)
    now = database_time(db)
    row = db.scalar(
        select(ProductVideo)
        .where(ProductVideo.product_id == product.id)
        .with_for_update()
    )
    before = logged(row) if row is not None else None
    if row is None:
        row = ProductVideo(
            product_id=product.id,
            provider=provider,
            source_url=source_url,
            embed_url=embed_url,
            title_vi=data.title_vi,
            title_en=data.title_en,
            poster_path=poster_path,
            rights_record=data.rights_record,
            revision=1,
            updated_at=now,
        )
        db.add(row)
    else:
        if data.revision != row.revision:
            raise HTTPException(
                409, detail={"code": "video_changed", "revision": row.revision}
            )
        row.provider = provider
        row.source_url = source_url
        row.embed_url = embed_url
        row.title_vi = data.title_vi
        row.title_en = data.title_en
        row.poster_path = poster_path
        row.rights_record = data.rights_record
        row.revision += 1
        row.updated_at = now
    db.flush()
    audit_change(
        db,
        user.id,
        "video.save",
        subject_id=product.id,
        target=product_names(db, product.id),
        changes=changed(before, logged(row)),
    )
    result = _view(product.slug, row)
    db.commit()
    return result


@router.delete("/admin/products/{slug}/video", status_code=204, dependencies=mutation)
def delete_product_video(slug: str, db: Database, user: Administrator) -> Response:
    product = _find_product(db, slug, lock=True)
    row = db.scalar(
        select(ProductVideo)
        .where(ProductVideo.product_id == product.id)
        .with_for_update()
    )
    if row is None:
        raise HTTPException(404, detail={"code": "video_not_found"})
    changes = changed(None, logged(row))
    db.delete(row)
    db.flush()
    audit_change(
        db,
        user.id,
        "video.delete",
        subject_id=product.id,
        target=product_names(db, product.id),
        changes=changes,
    )
    db.commit()
    return Response(status_code=204, headers={"Cache-Control": "no-store"})
