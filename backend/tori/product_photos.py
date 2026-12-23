import os
import shutil
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Lock
from typing import Annotated
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from fastapi.responses import FileResponse
from pydantic import BaseModel, ConfigDict, Field, StringConstraints
from sqlalchemy import and_, func, or_, select
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from tori.admin import Administrator, Operator
from tori.admin_audit import audit_change
from tori.auth import current_user, require_origin, session_cookie, token_hash
from tori.catalogue import photo_url
from tori.checkout import guest_cookie
from tori.db import Database
from tori.models import (
    GuestSession,
    Order,
    OrderAccessGrant,
    OrderClaim,
    OrderLine,
    Product,
    ProductPhoto,
)
from tori.order_access import grant_cookie

router = APIRouter()
write = [Depends(require_origin)]
max_bytes = 8 * 1024 * 1024
max_photos = 12
# shortcut: retired photos keep their files and count here, delete them when a product hits this.
max_uploads = 100
# One decoder at a time: its memory ceiling is most of the API container's.
decoder = Lock()
Alt = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=300)
]


class PhotoAlt(BaseModel):
    model_config = ConfigDict(extra="forbid")
    alt_vi: Alt
    alt_en: Alt


class PhotoView(PhotoAlt):
    id: UUID
    url: str
    retired: bool


class PhotoOrder(BaseModel):
    model_config = ConfigDict(extra="forbid")
    previous: list[UUID] = Field(max_length=max_photos)
    ids: list[UUID] = Field(max_length=max_photos)


def view(row: ProductPhoto) -> PhotoView:
    return PhotoView(
        id=row.id,
        url=photo_url(row.id),
        retired=row.retired,
        alt_vi=row.alt_vi,
        alt_en=row.alt_en,
    )


def storage_root() -> Path:
    configured = Path(os.getenv("TORI_PRODUCT_PHOTO_DIR", ""))
    root = configured.resolve()
    source = Path(__file__).resolve().parents[1]
    if (source.parent / "frontend").is_dir():
        source = source.parent
    if (
        not configured.is_absolute()
        or root.is_relative_to(source)
        or source.is_relative_to(root)
        or not root.is_dir()
    ):
        raise HTTPException(503, "Product photo storage unavailable")
    return root


def find_product(db: Session, slug: str, *, lock: bool = False) -> Product:
    query = select(Product).where(Product.slug == slug)
    product = db.scalar(query.with_for_update() if lock else query)
    if product is None:
        raise HTTPException(404, "Product not found")
    return product


def photos(
    db: Session, product_id: int, *, include_retired: bool = False
) -> list[ProductPhoto]:
    query = select(ProductPhoto).where(ProductPhoto.product_id == product_id)
    if not include_retired:
        query = query.where(ProductPhoto.retired.is_(False))
    return list(
        db.scalars(
            query.order_by(ProductPhoto.retired, ProductPhoto.position, ProductPhoto.id)
        )
    )


def reencode(content: bytes, output: Path) -> None:
    """Write any accepted photo as a new JPEG of limited size, without metadata."""
    if content.startswith(b"\x89PNG\r\n\x1a\n"):
        coder = "png"
    elif content.startswith(b"\xff\xd8\xff"):
        coder = "jpeg"
    else:
        raise HTTPException(415, "Use a PNG or JPEG image")
    command = shutil.which("magick") or shutil.which("convert")
    if command is None:
        raise HTTPException(503, "Product photo decoder unavailable")
    # Never queue: a waiting request keeps its database connection.
    if not decoder.acquire(blocking=False):
        raise HTTPException(503, "Another photo is being processed")
    try:
        subprocess.run(
            [
                command,
                # A 4096 x 4096 input needs 640 MiB on ImageMagick 7 HDRI.
                *("-limit", "memory", "640MiB"),
                *("-limit", "map", "0"),
                *("-limit", "disk", "0"),
                *("-limit", "width", "4096"),
                *("-limit", "height", "4096"),
                *("-limit", "thread", "1"),
                "-regard-warnings",
                f"{coder}:-[0]",
                *("-resize", "2048x2048>"),
                "-auto-orient",
                "-strip",
                *("-colorspace", "sRGB"),
                *("-background", "white"),
                *("-alpha", "remove"),
                *("-alpha", "off"),
                *("-quality", "85"),
                f"jpeg:{output}",
            ],
            input=content,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            check=True,
            timeout=20,
        )
    except (subprocess.CalledProcessError, subprocess.TimeoutExpired) as error:
        raise HTTPException(422, "Invalid or oversized image") from error
    finally:
        decoder.release()


def store_photo(
    db: Session, actor_id: UUID, slug: str, alt: PhotoAlt, content: bytes
) -> PhotoView:
    root = storage_root()
    photo_id = uuid4()
    try:
        with TemporaryDirectory(dir=root) as temporary:
            output = Path(temporary) / "photo.jpg"
            reencode(content, output)
            product = find_product(db, slug, lock=True)
            current = photos(db, product.id)
            uploaded = len(photos(db, product.id, include_retired=True))
            if len(current) >= max_photos or uploaded >= max_uploads:
                raise HTTPException(409, "Product gallery is full")
            position = current[-1].position + 1 if current else 0
            row = ProductPhoto(
                id=photo_id,
                product_id=product.id,
                position=position,
                **alt.model_dump(),
            )
            db.add(row)
            audit_change(db, actor_id, "photo.upload", subject_id=row.id)
            db.flush()
            result = view(row)
            stored = root / f"{photo_id}.jpg"
            os.link(output, stored)
            try:
                db.commit()
            except Exception:
                # If the outcome cannot be checked, this raises and keeps the file:
                # an orphan is harmless, a committed row without its file is not.
                db.rollback()
                if db.get(ProductPhoto, photo_id) is None:
                    stored.unlink()
                raise
    except OSError as error:
        raise HTTPException(503, "Product photo storage unavailable") from error
    return result


@router.get("/admin/products/{slug}/photos")
def gallery(slug: str, db: Database, user: Operator) -> list[PhotoView]:
    return [
        view(row) for row in photos(db, find_product(db, slug).id, include_retired=True)
    ]


async def read_body(request: Request) -> bytes:
    content = bytearray()
    async for chunk in request.stream():
        if len(content) + len(chunk) > max_bytes:
            raise HTTPException(413, "Photo exceeds 8 MiB")
        content.extend(chunk)
    return bytes(content)


@router.post("/admin/products/{slug}/photos", status_code=201, dependencies=write)
async def upload(
    slug: str,
    request: Request,
    db: Database,
    user: Administrator,
    alt_vi: Annotated[Alt, Query()],
    alt_en: Annotated[Alt, Query()],
) -> PhotoView:
    content = await read_body(request)
    alt = PhotoAlt(alt_vi=alt_vi, alt_en=alt_en)
    return await run_in_threadpool(store_photo, db, user.id, slug, alt, content)


@router.put("/admin/products/{slug}/photos/order", dependencies=write)
def reorder(
    slug: str, data: PhotoOrder, db: Database, user: Administrator
) -> list[PhotoView]:
    product = find_product(db, slug, lock=True)
    current = photos(db, product.id)
    by_id = {row.id: row for row in current}
    if data.previous != list(by_id):
        raise HTTPException(409, "Gallery order changed")
    if len(data.ids) != len(by_id) or set(data.ids) != by_id.keys():
        raise HTTPException(422, "Include every active photo once")
    for position, photo_id in enumerate(data.ids):
        by_id[photo_id].position = position
    result = [view(by_id[photo_id]) for photo_id in data.ids]
    audit_change(db, user.id, "photo.reorder", subject_id=product.id)
    db.commit()
    return result


def locked_photo(db: Session, slug: str, photo_id: UUID) -> ProductPhoto:
    product = find_product(db, slug, lock=True)
    row = db.get(ProductPhoto, photo_id)
    if row is None or row.product_id != product.id:
        raise HTTPException(404, "Photo not found")
    return row


@router.patch("/admin/products/{slug}/photos/{photo_id}", dependencies=write)
def update_alt(
    slug: str, photo_id: UUID, alt: PhotoAlt, db: Database, user: Administrator
) -> PhotoView:
    row = locked_photo(db, slug, photo_id)
    if row.retired:
        raise HTTPException(409, "Photo retired")
    row.alt_vi, row.alt_en = alt.alt_vi, alt.alt_en
    result = view(row)
    audit_change(db, user.id, "photo.alt", subject_id=row.id)
    db.commit()
    return result


@router.post("/admin/products/{slug}/photos/{photo_id}/retire", dependencies=write)
def retire(slug: str, photo_id: UUID, db: Database, user: Administrator) -> PhotoView:
    row = locked_photo(db, slug, photo_id)
    row.retired = True
    result = view(row)
    audit_change(db, user.id, "photo.retire", subject_id=row.id)
    db.commit()
    return result


def may_see_hidden(db: Session, request: Request, photo_id: UUID) -> bool:
    """Staff, or whoever may open an order that shows this photo (see owner_order)."""
    user = None
    if request.cookies.get(session_cookie):
        try:
            user = current_user(request, Response(), db)
        except HTTPException:
            pass
    if user is not None and user.role in ("admin", "staff"):
        return True
    principals: list[UUID] = []
    owns = []
    if user is not None and user.role == "customer":
        principals.append(user.id)
        owns.append(OrderClaim.user_id == user.id)
    if token := request.cookies.get(guest_cookie):
        principals.extend(
            db.scalars(
                select(GuestSession.id).where(
                    GuestSession.token_hash == token_hash(token),
                    GuestSession.expires_at > func.clock_timestamp(),
                )
            )
        )
    granted = select(OrderAccessGrant.order_id).where(
        OrderAccessGrant.token_hash
        == token_hash(request.cookies.get(grant_cookie, "")),
        OrderAccessGrant.expires_at > func.clock_timestamp(),
    )
    owns.append(
        and_(
            OrderClaim.order_id.is_(None),
            or_(Order.principal.in_(principals), Order.id.in_(granted)),
        )
    )
    # shortcut: scans order_lines.photos, add a GIN index when orders grow large.
    query = (
        select(OrderLine.id)
        .join(Order, Order.id == OrderLine.order_id)
        .outerjoin(OrderClaim, OrderClaim.order_id == Order.id)
        .where(OrderLine.photos.contains([{"url": photo_url(photo_id)}]), or_(*owns))
        .limit(1)
    )
    return db.scalar(query) is not None


@router.get("/catalogue/photos/{photo_id}", response_model=None)
def read_file(photo_id: UUID, request: Request, db: Database) -> FileResponse:
    row = db.execute(
        select(ProductPhoto.retired, Product.lifecycle)
        .join(Product, Product.id == ProductPhoto.product_id)
        .where(ProductPhoto.id == photo_id)
    ).one_or_none()
    if row is None:
        raise HTTPException(404, "Photo not found")
    public = not row.retired and row.lifecycle == "active"
    if not public and not may_see_hidden(db, request, photo_id):
        raise HTTPException(404, "Photo not found")
    path = storage_root() / f"{photo_id}.jpg"
    if not path.is_file():
        raise HTTPException(404, "Photo not found")
    return FileResponse(
        path,
        media_type="image/jpeg",
        headers={
            # Short, so that retiring a photo takes effect.
            "Cache-Control": "public, max-age=300" if public else "private, no-store",
            "X-Content-Type-Options": "nosniff",
        },
    )
