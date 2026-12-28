"""Questions about products, comments under articles and builds, and reports."""

from datetime import datetime
from typing import Annotated, Any, Literal
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from pydantic import AfterValidator, BaseModel, ConfigDict, Field
from sqlalchemy import ColumnElement, or_, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from tori import builds, reviews
from tori.admin_audit import Names, audit_change, product_names
from tori.auth import count_attempt, half_hour, require_origin
from tori.builds import Visible, words
from tori.checkout import conflict, lock_login_user
from tori.db import Database
from tori.fulfilment import staff_user
from tori.models import (
    ContentReport,
    DiscussionPost,
    JournalPost,
    LaunchBuild,
    OrderLine,
    Product,
    Review,
    User,
    Variant,
    removed,
)
from tori.order_access import account_deleted, customer
from tori.rates import database_time

router = APIRouter()
write = [Depends(require_origin)]
posts_per_half_hour = 10
reports_per_half_hour = 20
Topic = Literal["product", "journal", "build"]
Kind = Literal["post", "review", "build"]
Reason = Literal["spam", "abuse", "personal", "misleading", "other"]
Staffed = Annotated[str, words(500), Visible]


class Writing(BaseModel):
    model_config = ConfigDict(extra="forbid")
    body: Annotated[str, words(1000), Visible]
    author: (
        Annotated[str, words(40), Visible, AfterValidator(reviews.public_name)] | None
    ) = None


class Post(BaseModel):
    id: UUID
    body: str
    author: str | None
    created_at: datetime
    answer: str | None
    mine: bool
    hidden: bool = Field(description="Only its author still gets a hidden post")
    reason: str | None


class Posts(BaseModel):
    viewer: Literal["guest", "unverified", "customer", "staff"]
    items: list[Post]
    more: bool


def place_of(db: Session, topic: Topic, key: str) -> dict[str, Any]:
    """Which column a post of this page fills. Only what the public sees has one."""
    found: dict[str, Any] = {}
    if topic == "product":
        product = db.scalar(
            select(Product.id).where(Product.slug == key, Product.lifecycle == "active")
        )
        found = {"product_id": product}
    elif topic == "journal":
        post = db.get(JournalPost, key)
        found = {"journal_slug": key if post and post.state == "published" else None}
    else:
        try:
            build = db.get(LaunchBuild, UUID(key))
        except ValueError:
            build = None
        found = {"build_id": build.id if build and build.approved else None}
    if None in found.values():
        raise HTTPException(404, detail={"code": "page_not_found"})
    return found


def post_view(row: DiscussionPost, user_id: UUID | None) -> Post:
    return Post(
        id=row.id,
        body=row.body,
        author=row.author,
        created_at=row.created_at,
        answer=row.answer,
        mine=row.author_id == user_id,
        hidden=row.hidden,
        reason=row.moderation_reason if row.hidden else None,
    )


@router.get("/discussions/{topic}/{key}")
def posts(
    topic: Topic,
    key: str,
    request: Request,
    response: Response,
    db: Database,
    # shortcut: "show more" asks for a longer list; page by time past 500.
    limit: Annotated[int, Query(ge=1, le=500)] = 10,
) -> Posts:
    response.headers["Cache-Control"] = "no-store"
    try:
        user = lock_login_user(request, db, lock=False)
    except HTTPException:  # An ended session still reads what everyone reads.
        user = None
    user_id = user.id if user else None
    place = place_of(db, topic, key)
    rows = list(
        db.scalars(
            select(DiscussionPost)
            .filter_by(**place)
            .where(or_(~DiscussionPost.hidden, DiscussionPost.author_id == user_id))
            .order_by(DiscussionPost.created_at.desc(), DiscussionPost.id)
            .limit(limit + 1)
        )
    )
    return Posts(
        viewer="guest"
        if user is None
        else "staff"
        if user.role != "customer"
        else "customer"
        if user.email_verified_at
        else "unverified",
        items=[post_view(row, user_id) for row in rows[:limit]],
        more=len(rows) > limit,
    )


def count_half_hour(db: Session, key: str, most: int, code: str) -> None:
    # No longer window: a sign-in clears the counts that are over 30 minutes old.
    if count_attempt(db, key, half_hour()) > most:
        raise HTTPException(429, {"code": code}, {"Retry-After": "1800"})


@router.post("/discussions/{topic}/{key}", status_code=201, dependencies=write)
def publish(
    topic: Topic, key: str, data: Writing, request: Request, db: Database
) -> Post:
    with db.begin():
        user = customer(request, db)
        if user.email_verified_at is None:
            raise HTTPException(403, detail={"code": "email_unverified"})
        count_half_hour(db, f"post:{user.id}", posts_per_half_hour, "post_limit")
        row = DiscussionPost(
            id=uuid4(),
            author_id=user.id,
            **place_of(db, topic, key),
            **data.model_dump(),
        )
        db.add(row)
        db.flush()
        db.refresh(row)
        return post_view(row, user.id)


@router.delete("/discussions/posts/{post_id}", status_code=204, dependencies=write)
def remove(post_id: UUID, request: Request, db: Database) -> Response:
    with db.begin():
        user = customer(request, db)
        row = db.get(DiscussionPost, post_id, with_for_update=True)
        if row is None or row.author_id != user.id:
            raise HTTPException(404, detail={"code": "post_not_found"})
        db.delete(row)
    return Response(status_code=204)


class Report(BaseModel):
    model_config = ConfigDict(extra="forbid")
    reason: Reason
    note: Annotated[str, words(500), Visible] | None = None


def public(db: Session, kind: Kind, key: UUID) -> bool:
    """Whether everyone can read it now."""
    if kind == "review":
        review = db.get(Review, key)
        return review is not None and review.shown
    if kind == "build":
        build = db.get(LaunchBuild, key)
        return build is not None and build.approved is True
    post = db.get(DiscussionPost, key)
    return post is not None and not post.hidden


@router.post("/reports/{kind}/{key}", status_code=204, dependencies=write)
def report(
    kind: Kind, key: UUID, data: Report, request: Request, db: Database
) -> Response:
    with db.begin():
        # Staff report too: that is how what no customer reported reaches the queue.
        user = lock_login_user(request, db)
        if user is None:
            raise HTTPException(401, detail={"code": "session_required"})
        count_half_hour(db, f"report:{user.id}", reports_per_half_hour, "report_limit")
        if not public(db, kind, key):
            raise HTTPException(404, detail={"code": "content_not_found"})
        values = {"reporter_id": user.id, f"{kind}_id": key, **data.model_dump()}
        added = db.scalar(
            insert(ContentReport)
            .values(id=uuid4(), **values)
            .on_conflict_do_nothing()
            .returning(ContentReport.id)
        )
        if added is None:
            raise conflict("already_reported")
    return Response(status_code=204)


class Question(BaseModel):
    id: UUID
    body: str
    author: str | None
    created_at: datetime
    answer: str | None
    hidden: bool
    product: Names
    link: str


class Said(BaseModel):
    reason: Reason
    note: str | None


class Reported(BaseModel):
    kind: Kind
    id: UUID
    where: Names
    link: str
    author: str | None
    text: str
    hidden: bool
    open: bool
    decision: str | None = Field(description="Why staff last decided")
    reports: list[Said]
    allowed: bool = Field(description="Reviews are for administrators only")


class Community(BaseModel):
    questions: list[Question]
    reports: list[Reported]


def product_link(product: Product) -> str:
    return f"/{'bikes' if product.kind == 'bike' else 'gear'}/{product.slug}"


def place_names(db: Session, row: DiscussionPost) -> tuple[Names, str]:
    if row.product_id is not None:
        product = db.get_one(Product, row.product_id)
        return product_names(db, row.product_id), product_link(product)
    if row.journal_slug is not None:
        article = db.get_one(JournalPost, row.journal_slug)
        names = {"vi": article.title_vi, "en": article.title_en}
        return names, f"/journal/{row.journal_slug}"
    assert row.build_id is not None
    build = db.get_one(LaunchBuild, row.build_id)
    bike = builds.parts_of(db, [build.setup_id])[build.setup_id][0]
    return {"vi": bike.name_vi, "en": bike.name_en}, "/launch?section=builds"


Decided = tuple[datetime, str]


def own_decision(db: Session, kind: Kind, key: UUID) -> Decided | None:
    """The last reason that stands on the thing itself: not every one had a report."""
    if kind == "post":
        post = db.get_one(DiscussionPost, key)
        at, reason = post.moderated_at, post.moderation_reason
    elif kind == "build":
        build = db.get_one(LaunchBuild, key)
        at, reason = build.reviewed_at, build.reason
    else:
        change = reviews.last_change(db, key)
        if change is None or not change.for_author:  # Written for administrators.
            return None
        at, reason = change.recorded_at, change.reason
    return (at, reason) if at and reason else None


def shown_target(db: Session, kind: Kind, key: UUID) -> dict[str, Any]:
    """What a report is about, as staff read it."""
    if kind == "post":
        post = db.get_one(DiscussionPost, key)
        where, link = place_names(db, post)
        answer = f"\n\nTori: {post.answer}" if post.answer else ""
        return {
            "where": where,
            "link": link,
            "author": post.author,
            "text": post.body + answer,
            "hidden": post.hidden,
        }
    if kind == "review":
        review = db.get_one(Review, key)
        line = db.get_one(OrderLine, review.line_id)
        product = db.get_one(Product, db.get_one(Variant, line.variant_id).product_id)
        return {
            "where": product_names(db, product.id),
            "link": product_link(product),
            "author": review.display_name,
            "text": review.body,
            "hidden": not review.shown,
        }
    build = db.get_one(LaunchBuild, key)
    bike = builds.parts_of(db, [build.setup_id])[build.setup_id][0]
    return {
        "where": {"vi": bike.name_vi, "en": bike.name_en},
        "link": "/launch?section=builds",
        "author": build.author,
        "text": f"{build.name}\n\n{build.body}",
        "hidden": build.approved is False,
    }


Group = tuple[tuple[Kind, UUID], list[ContentReport], Decided | None]


def reported(db: Session, admin: bool) -> list[Reported]:
    """Open ones first, the longest wait on top; then the newest decisions."""
    groups: dict[tuple[Kind, UUID], list[ContentReport]] = {}
    # shortcut: reads every report to group them; group in SQL past a few thousand.
    for row in db.scalars(select(ContentReport).order_by(ContentReport.created_at)):
        kind: Kind = "post" if row.post_id else "review" if row.review_id else "build"
        key = row.post_id or row.review_id or row.build_id
        assert key is not None
        groups.setdefault((kind, key), []).append(row)

    def decided(rows: list[ContentReport]) -> Decided | None:
        made = [
            (row.decided_at, row.decision_reason)
            for row in rows
            if row.decided_at and row.decision_reason
        ]
        return max(made, default=None)

    waiting: list[Group] = []
    done: list[Group] = []
    for target, rows in groups.items():
        closed = all(row.decided_at for row in rows)
        (done if closed else waiting).append((target, rows, decided(rows)))
    done.sort(key=lambda one: one[2] or (datetime.min, ""), reverse=True)
    return [
        Reported(
            kind=kind,
            id=key,
            open=any(row.decided_at is None for row in rows),
            decision=max(
                filter(None, (last, own_decision(db, kind, key))), default=(None, None)
            )[1],
            reports=[Said.model_validate(row, from_attributes=True) for row in rows],
            allowed=admin or kind != "review",
            **shown_target(db, kind, key),
        )
        for (kind, key), rows, last in waiting + done[:50]
    ]


@router.get("/staff/community")
def community(request: Request, response: Response, db: Database) -> Community:
    response.headers["Cache-Control"] = "no-store"
    actor = staff_user(request, db)
    asked = DiscussionPost.product_id.is_not(None)
    waits = DiscussionPost.answer.is_(None) & ~DiscussionPost.hidden

    def questions(
        which: ColumnElement[bool], *order: ColumnElement[Any]
    ) -> list[DiscussionPost]:
        query = select(DiscussionPost).where(asked, which).order_by(*order)
        return list(db.scalars(query.limit(100)))

    # shortcut: 100 waiting and 100 others; add pages when the shop has more.
    rows = questions(waits, DiscussionPost.created_at.asc()) + questions(
        ~waits, DiscussionPost.created_at.desc()
    )
    found = []
    for row in rows:
        where, link = place_names(db, row)
        found.append(
            Question(
                id=row.id,
                body=row.body,
                author=row.author,
                created_at=row.created_at,
                answer=row.answer,
                hidden=row.hidden,
                product=where,
                link=link,
            )
        )
    return Community(questions=found, reports=reported(db, actor.role == "admin"))


class Answer(BaseModel):
    model_config = ConfigDict(extra="forbid")
    answer: Annotated[str, words(2000), Visible]
    before: str | None = Field(description="The answer that the page showed")


@router.put("/staff/questions/{post_id}/answer", status_code=204, dependencies=write)
def answer(post_id: UUID, data: Answer, request: Request, db: Database) -> Response:
    with db.begin():
        actor = staff_user(request, db)
        row = db.get(DiscussionPost, post_id, with_for_update=True)
        if row is None or row.product_id is None:
            raise HTTPException(404, detail={"code": "question_not_found"})
        if row.answer != data.before:
            raise conflict("answer_changed")
        before = "waiting" if row.answer is None else "answered"
        now = database_time(db)
        row.answer, row.answered_by, row.answered_at = data.answer, actor.id, now
        audit_change(
            db,
            actor.id,
            "question.answer",
            subject_id=post_id,
            # The product only: the answer may repeat what the customer wrote.
            target=product_names(db, row.product_id),
            changes={"state": [before, "answered"]},
        )
    return Response(status_code=204)


class Decision(BaseModel):
    model_config = ConfigDict(extra="forbid")
    hidden: bool = Field(strict=True)
    was_hidden: bool = Field(strict=True, description="What the page showed")
    reason: Staffed


def apply(
    db: Session, actor: User, kind: Kind, key: UUID, data: Decision, report: str | None
) -> None:
    """Hide or restore, through the same code and log as the page of that kind."""
    if kind == "review":
        reviews.set_visibility(
            db,
            actor.id,
            key,
            reviews.Visibility(hidden=data.hidden, reason=data.reason),
        )
    elif kind == "build":
        build = db.get_one(LaunchBuild, key, with_for_update=True)
        builds.decide(
            db,
            actor.id,
            key,
            builds.Review(
                state=builds.state_of(build),
                approved=not data.hidden,
                reason=data.reason if data.hidden else None,
            ),
        )
    else:
        post = db.get_one(DiscussionPost, key)
        where, _ = place_names(db, post)
        now = database_time(db)
        post.hidden, post.moderation_reason = data.hidden, data.reason
        post.moderated_by, post.moderated_at = actor.id, now
        states = ["shown", "hidden"] if data.hidden else ["hidden", "shown"]
        audit_change(
            db,
            actor.id,
            "post.moderate",
            subject_id=key,
            target=where,
            changes={"state": states},
            # A report keeps its reason for good; the post only its last one.
            reason_ref=report or f"post:{now.isoformat()}",
        )


@router.patch("/staff/content/{kind}/{key}", status_code=204, dependencies=write)
def moderate(
    kind: Kind, key: UUID, data: Decision, request: Request, db: Database
) -> Response:
    model = {"post": DiscussionPost, "review": Review, "build": LaunchBuild}[kind]
    with db.begin():
        actor = staff_user(request, db, admin_only=kind == "review")
        if db.get(model, key, with_for_update=True) is None:
            raise HTTPException(404, detail={"code": "content_not_found"})
        current = shown_target(db, kind, key)
        if current["hidden"] != data.was_hidden:
            raise conflict("content_changed")
        reason = data.reason
        if kind == "review" and account_deleted(db, db.get_one(Review, key).author_id):
            reason = removed
        now = database_time(db)
        column = getattr(ContentReport, f"{kind}_id")
        # Only the open ones: the log still points to the reasons of the others.
        closed = db.scalars(
            update(ContentReport)
            .where(column == key, ContentReport.decided_at.is_(None))
            .values(decided_by=actor.id, decided_at=now, decision_reason=reason)
            .returning(ContentReport.id)
        ).all()
        ref = f"report:{closed[0]}:{now.isoformat()}" if closed else None
        if current["hidden"] != data.hidden:
            # A build keeps a reason only while refused: this one would be lost.
            if ref is None and kind == "build" and not data.hidden:
                raise conflict("no_open_report")
            apply(db, actor, kind, key, data, ref)
            # A build loses the reason when restored; record it in report.close.
            # Posts and reviews keep the reason through apply(), so only builds need this.
            if ref and kind == "build":
                audit_change(
                    db,
                    actor.id,
                    "report.close",
                    subject_id=key,
                    target=current["where"],
                    changes={
                        "state": [
                            "hidden" if data.was_hidden else "shown",
                            "hidden" if data.hidden else "shown",
                        ]
                    },
                    reason_ref=ref,
                )
        else:  # Nothing changed: record why.
            if ref is None:
                raise conflict("content_changed")
            audit_change(
                db,
                actor.id,
                "report.close",
                subject_id=key,
                target=current["where"],
                changes={"state": ["hidden" if data.hidden else "shown"]},
                reason_ref=ref,
            )
    return Response(status_code=204)
