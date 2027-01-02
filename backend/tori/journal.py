from datetime import datetime
from typing import Annotated, Any, Literal
from urllib.parse import urlsplit

from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator
from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from tori.admin_audit import (
    AuditAction,
    AuditField,
    audit_change,
    changed,
    fields,
    product_names,
)
from tori.auth import current_user, require_origin
from tori.catalogue import Language, catalogue_poster
from tori.db import Database
from tori.knowledge import refresh
from tori.models import JournalPost, Product, ProductMedia, User

router = APIRouter()
Slug = Annotated[
    str, StringConstraints(max_length=100, pattern=r"^[a-z0-9]+(-[a-z0-9]+)*$")
]


def administrator(user: Annotated[User, Depends(current_user)]) -> None:
    if user.role != "admin":
        raise HTTPException(403, "Administrator access required")


admin = APIRouter(prefix="/admin/journal", dependencies=[Depends(administrator)])
write = [Depends(require_origin)]


class Copy(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: Annotated[str, StringConstraints(strip_whitespace=True, max_length=180)] = ""
    description: Annotated[
        str, StringConstraints(strip_whitespace=True, max_length=320)
    ] = ""
    body: str = Field(default="", max_length=30_000)

    @field_validator("title", "description", "body")
    @classmethod
    def valid_text(cls, value: str) -> str:
        if "\x00" in value or any(
            0xD800 <= ord(character) <= 0xDFFF for character in value
        ):
            raise ValueError("Invalid Unicode text")
        return value

    def complete(self) -> bool:
        return bool(self.title and self.description and self.body.strip())


class Cover(BaseModel):
    model_config = ConfigDict(extra="forbid")

    product_id: int = Field(gt=0, le=2_147_483_647)
    url: str = Field(min_length=1, max_length=2048)


class Photo(Cover):
    product_slug: str


class Content(BaseModel):
    model_config = ConfigDict(extra="forbid")

    vi: Copy
    en: Copy
    cover: Cover | None = None


class Create(Content):
    slug: Slug


class Update(Content):
    revision: int = Field(ge=1)


class Transition(BaseModel):
    model_config = ConfigDict(extra="forbid")

    revision: int = Field(ge=1)


class PostSummary(BaseModel):
    slug: str
    state: str
    title_vi: str
    title_en: str


class PostDetail(Content):
    slug: str
    state: str
    revision: int


class GuideLink(BaseModel):
    slug: str
    title: str


class ArticleSummary(GuideLink):
    description: str
    published_at: datetime
    cover_url: str | None


class Article(ArticleSummary):
    body: str


def photo_url_allowed(url: str) -> bool:
    if len(url) > 2048 or any(
        character.isspace() or character == "\\" for character in url
    ):
        return False
    try:
        parsed = urlsplit(url)
        if url.startswith("/"):
            return not url.startswith("//") and not parsed.netloc
        return (
            parsed.scheme == "https"
            and bool(parsed.hostname)
            and parsed.username is None
        )
    except ValueError:
        return False


def photos(db: Session, product_ids: set[int] | None = None) -> list[Photo]:
    products = (
        select(Product).where(Product.lifecycle == "active").order_by(Product.slug)
    )
    posters = (
        select(ProductMedia.product_id, ProductMedia.poster_path)
        .join(Product, Product.id == ProductMedia.product_id)
        .where(
            Product.lifecycle == "active", ProductMedia.photo_reviewed_at.is_not(None)
        )
        .order_by(ProductMedia.id)
    )
    if product_ids is not None:
        products = products.where(Product.id.in_(product_ids))
        posters = posters.where(ProductMedia.product_id.in_(product_ids))
    by_product: dict[int, list[str]] = {}
    for key, path in db.execute(posters):
        by_product.setdefault(key, []).append(path)
    available: list[Photo] = []
    for product in db.scalars(products):
        paths = by_product.get(product.id, [])
        primary = catalogue_poster(product)
        if primary is not None:
            paths = [primary, *paths]
        available.extend(
            Photo(product_id=product.id, product_slug=product.slug, url=path)
            for path in dict.fromkeys(paths)
            if photo_url_allowed(path)
        )
    return available


def cover_available(db: Session, cover: Cover) -> bool:
    return any(photo.url == cover.url for photo in photos(db, {cover.product_id}))


def stored_cover(post: JournalPost) -> Cover | None:
    if post.cover_product_id is None or post.cover_url is None:
        return None
    return Cover(product_id=post.cover_product_id, url=post.cover_url)


def shown_cover(db: Session, post: JournalPost) -> str | None:
    """The stored cover, while its product still offers that photo."""
    cover = stored_cover(post)
    return cover.url if cover and cover_available(db, cover) else None


def copy_for(post: JournalPost, locale: Language) -> Copy:
    if locale == "vi":
        return Copy(
            title=post.title_vi, description=post.description_vi, body=post.body_vi
        )
    return Copy(title=post.title_en, description=post.description_en, body=post.body_en)


def values(db: Session, content: Content) -> dict[str, str | int | None]:
    if content.cover and not cover_available(db, content.cover):
        raise HTTPException(422, "Select an available product photo")
    return {
        "title_vi": content.vi.title,
        "description_vi": content.vi.description,
        "body_vi": content.vi.body,
        "title_en": content.en.title,
        "description_en": content.en.description,
        "body_en": content.en.body,
        "cover_product_id": content.cover.product_id if content.cover else None,
        "cover_url": content.cover.url if content.cover else None,
    }


def find_post(
    db: Session, slug: str, *, published: bool = False, revision: int | None = None
) -> JournalPost:
    query = select(JournalPost).where(JournalPost.slug == slug)
    if published:
        query = query.where(JournalPost.state == "published")
    if revision is not None:
        query = query.with_for_update()
    post = db.scalar(query)
    if post is None:
        raise HTTPException(404, "Journal post not found")
    if revision is not None and post.revision != revision:
        raise HTTPException(409, "Journal post changed; reload it first")
    return post


def detail(post: JournalPost) -> PostDetail:
    return PostDetail(
        slug=post.slug,
        state=post.state,
        revision=post.revision,
        vi=copy_for(post, "vi"),
        en=copy_for(post, "en"),
        cover=stored_cover(post),
    )


def titles(post: JournalPost) -> dict[str, str]:
    """A draft may still have a title in one language, or none."""
    return {
        "vi": post.title_vi or post.title_en or post.slug,
        "en": post.title_en or post.title_vi or post.slug,
    }


def texts(db: Session, post: JournalPost) -> dict[AuditField, Any]:
    return {
        **fields(
            post,
            "title_vi",
            "title_en",
            "description_vi",
            "description_en",
            "body_vi",
            "body_en",
        ),
        "cover": product_names(db, post.cover_product_id)
        if post.cover_product_id is not None
        else None,
    }


@admin.get("")
def admin_posts(db: Database) -> list[PostSummary]:
    return [
        PostSummary(slug=slug, state=state, title_vi=title_vi, title_en=title_en)
        for slug, state, title_vi, title_en in db.execute(
            select(
                JournalPost.slug,
                JournalPost.state,
                JournalPost.title_vi,
                JournalPost.title_en,
            ).order_by(JournalPost.slug)
        )
    ]


@admin.get("/photos")
def admin_photos(db: Database) -> list[Photo]:
    return photos(db)


@admin.get("/posts/{slug}")
def admin_post(db: Database, slug: Slug) -> PostDetail:
    return detail(find_post(db, slug))


@admin.post("/posts", status_code=201, dependencies=write)
def create_post(
    db: Database, data: Create, user: Annotated[User, Depends(current_user)]
) -> PostDetail:
    post = db.scalar(
        insert(JournalPost)
        .values(slug=data.slug, **values(db, data))
        .on_conflict_do_nothing(index_elements=[JournalPost.slug])
        .returning(JournalPost)
    )
    if post is None:
        raise HTTPException(409, "Journal slug already exists")
    result = detail(post)
    audit_change(
        db,
        user.id,
        "journal.create",
        subject_id=data.slug,
        target=titles(post),
        changes=changed(None, texts(db, post)),
    )
    db.commit()
    return result


@admin.put("/posts/{slug}", dependencies=write)
def update_post(
    db: Database, slug: Slug, data: Update, user: Annotated[User, Depends(current_user)]
) -> PostDetail:
    post = find_post(db, slug, revision=data.revision)
    if post.state != "draft":
        raise HTTPException(409, "Only drafts can be edited")
    target, before = titles(post), texts(db, post)
    for name, value in values(db, data).items():
        setattr(post, name, value)
    post.revision += 1
    result = detail(post)
    audit_change(
        db,
        user.id,
        "journal.update",
        subject_id=slug,
        target=target,
        changes=changed(before, texts(db, post)),
    )
    db.commit()
    return result


transitions: dict[str, AuditAction] = {
    "publish": "journal.publish",
    "unpublish": "journal.unpublish",
    "archive": "journal.archive",
}


@admin.post("/posts/{slug}/{action}", dependencies=write)
def transition_post(
    db: Database,
    slug: Slug,
    action: Literal["publish", "unpublish", "archive"],
    data: Transition,
    user: Annotated[User, Depends(current_user)],
) -> PostDetail:
    post = find_post(db, slug, revision=data.revision)
    before = post.state
    if action == "publish" and post.state == "draft":
        if not all(copy_for(post, locale).complete() for locale in ("vi", "en")):
            raise HTTPException(422, "Complete both languages before publishing")
        cover = stored_cover(post)
        if post.cover_url and (cover is None or not cover_available(db, cover)):
            raise HTTPException(422, "Select an available product photo")
        # The query autoflushes, so it must run before the row turns published.
        post.published_at = db.scalar(select(func.now()))
        post.state = "published"
    elif action == "unpublish" and post.state == "published":
        post.state = "draft"
        post.published_at = None
    elif action == "archive" and post.state in {"draft", "published"}:
        post.state = "archived"
        post.published_at = None
    else:
        raise HTTPException(409, "Invalid journal state transition")
    post.revision += 1
    result = detail(post)
    refresh(db)  # The assistant answers from published articles.
    audit_change(
        db,
        user.id,
        transitions[action],
        subject_id=slug,
        target=titles(post),
        changes={"state": [before, post.state]},
    )
    db.commit()
    return result


@router.get("/journal")
def articles(
    db: Database, response: Response, locale: Language = "vi"
) -> list[ArticleSummary]:
    response.headers["Cache-Control"] = "no-store"
    posts = db.scalars(
        select(JournalPost)
        .where(JournalPost.state == "published")
        .order_by(JournalPost.published_at.desc(), JournalPost.slug)
    ).all()
    covers = [stored_cover(post) for post in posts]
    offered = photos(db, {cover.product_id for cover in covers if cover})
    shown = {(photo.product_id, photo.url) for photo in offered}
    found = []
    for post, cover in zip(posts, covers, strict=True):
        if post.published_at is None:
            continue
        copy = copy_for(post, locale)
        found.append(
            ArticleSummary(
                slug=post.slug,
                title=copy.title,
                description=copy.description,
                published_at=post.published_at,
                cover_url=cover.url
                if cover and (cover.product_id, cover.url) in shown
                else None,
            )
        )
    return found


@router.get("/journal/{slug}")
def article(
    db: Database, response: Response, slug: Slug, locale: Language = "vi"
) -> Article:
    response.headers["Cache-Control"] = "no-store"
    post = find_post(db, slug, published=True)
    if post.published_at is None:
        raise HTTPException(404, "Journal post not found")
    copy = copy_for(post, locale)
    return Article(
        slug=post.slug,
        title=copy.title,
        description=copy.description,
        body=copy.body,
        published_at=post.published_at,
        cover_url=shown_cover(db, post),
    )


@router.get("/products/{slug}/guides")
def product_guides(
    db: Database, response: Response, slug: str, locale: Language = "vi"
) -> list[GuideLink]:
    response.headers["Cache-Control"] = "no-store"
    category = (
        select(Product.category)
        .where(Product.slug == slug, Product.lifecycle == "active")
        .correlate(None)
        .scalar_subquery()
    )
    title = JournalPost.title_vi if locale == "vi" else JournalPost.title_en
    rows = db.execute(
        select(JournalPost.slug, title)
        .join(Product, Product.id == JournalPost.cover_product_id)
        .where(
            JournalPost.state == "published",
            Product.lifecycle == "active",
            Product.category == category,
        )
        .order_by(JournalPost.published_at.desc(), JournalPost.slug)
    )
    return [
        GuideLink(slug=post_slug, title=post_title) for post_slug, post_title in rows
    ]


router.include_router(admin)
