from datetime import datetime
from typing import Annotated, Any, Literal, cast
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    JsonValue,
    StringConstraints,
    computed_field,
)
from sqlalchemy import delete, func, or_, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session
from sqlalchemy.sql import ColumnElement, SQLColumnExpression

from tori.accents import fold, folded
from tori.address import normalize_email
from tori.admin_audit import (
    AuditAction,
    AuditField,
    audit_change,
    changed,
    fields,
    named,
    product_names,
    reasons,
)
from tori.auth import current_user, require_origin
from tori.catalogue import Kind, catalogue_poster
from tori.db import Database
from tori.models import (
    AdminAuditEvent,
    Bike,
    Brand,
    Inventory,
    MailProof,
    OrderHistory,
    Payment,
    PreOwnedBike,
    ProductCategory,
    ProductMedia,
    ProductPhoto,
    ProductTag,
    ProductTagLink,
    ProductTranslation,
    Refund,
    ReturnClaim,
    StockMovement,
    Store,
    User,
    Variant,
)
from tori.models import Product as CatalogueProduct
from tori.rates import database_time, local_time
from tori.real_catalogue import MakerNote

router = APIRouter(prefix="/admin")
Locale = Literal["vi", "en"]
Name = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=180)
]


def operator(user: Annotated[User, Depends(current_user)]) -> User:
    if user.role not in {"admin", "staff"}:
        raise HTTPException(403, "Staff access required")
    return user


Operator = Annotated[User, Depends(operator)]


def administrator(user: Operator) -> User:
    if user.role != "admin":
        raise HTTPException(403, "Administrator access required")
    return user


Administrator = Annotated[User, Depends(administrator)]


class CategoryCopy(BaseModel):
    model_config = ConfigDict(extra="forbid", from_attributes=True)
    name_vi: Name
    name_en: Name


class CategoryCreate(CategoryCopy):
    code: str = Field(
        min_length=1, max_length=80, pattern=r"^[a-z0-9]+(?:-[a-z0-9]+)*$"
    )


# The shop catalogue shares some codes between groups, notably road and kids.
category_codes: dict[Kind, set[str]] = {
    "bike": {"city", "e-bike", "folding", "gravel", "kids", "mtb", "road"},
    "helmet": {"adult", "kids", "road"},
    "accessory": {
        "bag",
        "bottle",
        "bottle-cage",
        "bottle-cage-mount",
        "child-seat",
        "fender",
        "front-light",
        "kickstand",
        "light-set",
        "lock",
        "pannier",
        "phone-mount",
        "rear-light",
        "rear-rack",
    },
    "part": {
        "bar-tape",
        "brake-pads",
        "cable",
        "chain",
        "inner-tube",
        "pedals",
        "saddle",
        "tyre",
    },
    "tool": {
        "cleaner",
        "floor-pump",
        "lube",
        "mini-pump",
        "multi-tool",
        "tyre-lever",
        "tyre-tool",
    },
    "wear": {"bib-shorts", "gloves", "jersey", "shoes", "socks"},
    "electronics": {"cadence-sensor", "gps-computer", "indoor-trainer"},
}


def category_kinds(code: str) -> list[Kind]:
    # Custom categories have no group assigned in the category editor.
    return [kind for kind, codes in category_codes.items() if code in codes]


class CategoryView(CategoryCopy):
    code: str
    retired: bool

    @computed_field  # type: ignore[prop-decorator]
    @property
    def kinds(self) -> list[Kind]:
        return category_kinds(self.code)


@router.get("/categories")
def categories(db: Database, user: Operator) -> list[CategoryView]:
    return [
        CategoryView.model_validate(row)
        for row in db.scalars(
            select(ProductCategory).order_by(
                ProductCategory.retired, ProductCategory.code
            )
        )
    ]


@router.post("/categories", status_code=201, dependencies=[Depends(require_origin)])
def create_category(
    data: CategoryCreate, db: Database, user: Administrator
) -> CategoryView:
    row = db.scalar(
        insert(ProductCategory)
        .values(**data.model_dump())
        .on_conflict_do_nothing()
        .returning(ProductCategory)
    )
    if row is None:
        raise HTTPException(409, "Category code already exists")
    result = CategoryView.model_validate(row)
    audit_change(
        db,
        user.id,
        "category.create",
        subject_id=row.code,
        target=named(row),
        changes=changed(None, fields(row, "name_vi", "name_en")),
    )
    db.commit()
    return result


def locked_category(db: Session, code: str) -> ProductCategory:
    row = db.get(ProductCategory, code, with_for_update=True)
    if row is None:
        raise HTTPException(404, "Category not found")
    return row


def check_product_category(db: Session, code: str, kind: Kind) -> None:
    if locked_category(db, code).retired:
        raise HTTPException(409, detail={"code": "category_retired"})
    kinds = category_kinds(code)
    if kinds and kind not in kinds:
        raise HTTPException(409, detail={"code": "category_kind_mismatch"})


@router.patch("/categories/{code}", dependencies=[Depends(require_origin)])
def rename_category(
    code: str, data: CategoryCopy, db: Database, user: Administrator
) -> CategoryView:
    row = locked_category(db, code)
    target, before = named(row), fields(row, "name_vi", "name_en")
    row.name_vi, row.name_en = data.name_vi, data.name_en
    result = CategoryView.model_validate(row)
    audit_change(
        db,
        user.id,
        "category.rename",
        subject_id=row.code,
        target=target,
        changes=changed(before, fields(row, "name_vi", "name_en")),
    )
    db.commit()
    return result


@router.post("/categories/{code}/retire", dependencies=[Depends(require_origin)])
def retire_category(code: str, db: Database, user: Administrator) -> CategoryView:
    row = locked_category(db, code)
    was = row.retired
    row.retired = True
    result = CategoryView.model_validate(row)
    audit_change(
        db,
        user.id,
        "category.retire",
        subject_id=row.code,
        target=named(row),
        changes=changed({"retired": was}, {"retired": True}),
    )
    db.commit()
    return result


class AuditRefund(BaseModel):
    amount_minor: int
    currency: str
    # Why staff paid it another way.
    reason: str | None


class AuditEntry(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    occurred_at: datetime
    actor_id: UUID
    actor_email: str | None = None
    # Any name: after a rollback, a newer release has left actions this one does not know.
    action: str
    subject_id: str | None
    store_id: int | None
    details: dict[str, int | None] | None
    # The order that the change belongs to.
    order_id: UUID | None = None
    refund: AuditRefund | None = None
    # The name at the time of the change, in both languages.
    target: dict[str, str] | None = None
    # The account whose role changed, by its address of today.
    person_email: str | None = None
    # [before, after] or [value]. Empty: nothing had a value. None: not recorded.
    changes: dict[str, list[JsonValue]] | None = None
    reason: str | None = None


class AuditPage(BaseModel):
    entries: list[AuditEntry]
    next_before: int | None


def order_subject(row: AdminAuditEvent) -> UUID | None:
    """Entries of these kinds have always named the order itself."""
    if row.subject_id is None or not (
        row.action.startswith("cash.")
        or row.action in ("order.collect", "order.handover", "order.ready")
    ):
        return None
    return UUID(row.subject_id)


@router.get("/audit")
def audit_log(
    db: Database,
    user: Operator,
    response: Response,
    actor_id: UUID | None = None,
    actor_email: Annotated[
        str | None, Query(max_length=320, pattern=r"^[^\x00]*$")
    ] = None,
    action: AuditAction | None = None,
    since: datetime | None = None,
    until: datetime | None = None,
    before: Annotated[int | None, Query(gt=0, le=9_223_372_036_854_775_807)] = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 30,
) -> AuditPage:
    if user.role != "admin":
        raise HTTPException(403, "Administrator access required")
    response.headers["Cache-Control"] = "no-store"
    if (
        (since is not None and since.utcoffset() is None)
        or (until is not None and until.utcoffset() is None)
        or (since is not None and until is not None and since >= until)
    ):
        raise HTTPException(422, "Use an increasing date range with time zones")
    query = select(AdminAuditEvent).order_by(AdminAuditEvent.id.desc()).limit(limit + 1)
    if actor_id is not None:
        query = query.where(AdminAuditEvent.actor_id == actor_id)
    if actor_email is not None:
        query = query.join(User, User.id == AdminAuditEvent.actor_id).where(
            User.email == normalize_email(actor_email)
        )
    if action is not None:
        query = query.where(AdminAuditEvent.action == action)
    if since is not None:
        query = query.where(AdminAuditEvent.occurred_at >= since)
    if until is not None:
        query = query.where(AdminAuditEvent.occurred_at < until)
    if before is not None:
        query = query.where(AdminAuditEvent.id < before)
    rows = list(db.scalars(query))
    people = {
        row.id: UUID(row.subject_id)
        for row in rows
        if row.subject_id
        and row.action
        in ("role.change", "staff.lock", "staff.unlock", "staff.two_step_reset")
    }
    invited = {
        str(proof_id): email
        for proof_id, email in db.execute(
            select(MailProof.id, MailProof.email).where(
                MailProof.id.in_(
                    UUID(row.subject_id)
                    for row in rows
                    if row.subject_id
                    and row.action in ("staff.invite", "staff.withdraw")
                )
            )
        )
    }
    emails = {
        row.id: row.email
        for row in db.execute(
            select(User.id, User.email).where(
                User.id.in_({entry.actor_id for entry in rows} | {*people.values()})
            )
        )
    }
    why = reasons(db, rows)
    orders = {
        str(claim_id): order_id
        for claim_id, order_id in db.execute(
            select(ReturnClaim.id, ReturnClaim.order_id).where(
                ReturnClaim.id.in_(
                    [
                        UUID(row.subject_id)
                        for row in rows
                        if row.subject_id and row.action.startswith("return.")
                    ]
                )
            )
        )
    }
    refunds: dict[str, AuditRefund] = {}
    for refund, currency, details in db.execute(
        select(Refund, Payment.currency, OrderHistory.details)
        .join(Payment, Payment.order_id == Refund.order_id)
        .outerjoin(
            OrderHistory,
            (OrderHistory.order_id == Refund.order_id)
            & (OrderHistory.operation == func.concat("cash:by_hand:", Refund.id)),
        )
        .where(
            Refund.id.in_(
                [
                    UUID(row.subject_id)
                    for row in rows
                    if row.subject_id and row.action.startswith("refund.")
                ]
            )
        )
    ):
        orders[str(refund.id)] = refund.order_id
        refunds[str(refund.id)] = AuditRefund(
            amount_minor=refund.amount_minor,
            currency=currency,
            reason=(details or {}).get("reason"),
        )
    return AuditPage(
        entries=[
            AuditEntry.model_validate(row).model_copy(
                update={
                    "actor_email": emails.get(row.actor_id),
                    "person_email": emails.get(people[row.id])
                    if row.id in people
                    else invited.get(row.subject_id or ""),
                    "order_id": row.order_id
                    or orders.get(row.subject_id or "")
                    or order_subject(row),
                    "reason": why.get(row.id),
                    "refund": refunds.get(row.subject_id or ""),
                }
            )
            for row in rows[:limit]
        ],
        next_before=rows[limit - 1].id if len(rows) > limit else None,
    )


class ProductCard(BaseModel):
    slug: str
    kind: Kind
    category: str
    name: str
    published: bool
    lifecycle: str


class Copy(BaseModel):
    model_config = ConfigDict(extra="forbid", from_attributes=True)

    name: Name
    description: str = Field(max_length=5_000)


# Of a brand or a tag.
ListCode = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)
]


class ProductUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    revision: int = Field(ge=1)
    vi: Copy
    en: Copy
    box_contents: MakerNote | None = None
    assembly: MakerNote | None = None
    category: (
        Annotated[
            str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)
        ]
        | None
    ) = None
    brand_code: ListCode | None = None
    tags: list[ListCode] | None = Field(default=None, max_length=30)
    lifecycle: Literal["draft", "active", "archived"] | None = None
    # The administrator was asked: the shop will say that there is no photo.
    without_photo: bool = False


class Stock(BaseModel):
    sku: str
    store: str
    available: int


class Product(BaseModel):
    slug: str
    kind: Kind
    lifecycle: str
    provenance: dict[str, JsonValue]
    category: str
    brand_code: str | None = None
    tags: list[str] = Field(default_factory=list)
    published: bool
    revision: int
    translations: dict[str, Copy]
    box_contents: MakerNote | None = None
    assembly: MakerNote | None = None
    stock: list[Stock]


@router.get("/products")
def products(
    db: Database,
    user: Operator,
    locale: Locale = "vi",
    kind: Kind | None = None,
    category: Annotated[str | None, Query(max_length=80)] = None,
    search: Annotated[str | None, Query(max_length=180)] = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 100,
    offset: Annotated[int, Query(ge=0, le=2_147_483_647)] = 0,
) -> list[ProductCard]:
    translations = (
        select(ProductTranslation.name)
        .where(
            ProductTranslation.product_id == CatalogueProduct.id,
            ProductTranslation.locale == locale,
        )
        .scalar_subquery()
    )
    query = select(CatalogueProduct, translations).order_by(CatalogueProduct.slug)
    if kind is not None:
        query = query.where(CatalogueProduct.kind == kind)
    if category is not None:
        query = query.where(CatalogueProduct.category == category)
    if search is not None and (term := fold(search.strip())):
        query = query.where(
            or_(
                CatalogueProduct.slug.icontains(term, autoescape=True),
                folded(translations).contains(term, autoescape=True),
            )
        )
    rows = db.execute(query.limit(limit).offset(offset))
    return [
        ProductCard(
            slug=bike.slug,
            kind=cast(Kind, bike.kind),
            name=name or bike.slug,
            category=bike.category,
            published=bike.lifecycle == "active",
            lifecycle=bike.lifecycle,
        )
        for bike, name in rows
    ]


def product_view(
    db: Session, bike: CatalogueProduct, user: User, locale: Locale
) -> Product:
    copy = db.scalars(
        select(ProductTranslation).where(ProductTranslation.product_id == bike.id)
    )
    stock = (
        select(
            Variant.sku,
            Store.name_vi if locale == "vi" else Store.name_en,
            func.sum(Inventory.on_hand - Inventory.held),
        )
        .select_from(Inventory)
        .join(Variant, Inventory.variant_id == Variant.id)
        .join(Store, Inventory.store_id == Store.id)
        .where(Variant.product_id == bike.id, Variant.archived.is_(False))
        .group_by(Variant.sku, Store.id)
        .order_by(Variant.sku, Store.code)
    )
    if user.role == "staff":
        stock = stock.where(Inventory.store_id == user.store_id)
    tags = list(
        db.scalars(
            select(ProductTagLink.tag_code)
            .where(ProductTagLink.product_id == bike.id)
            .order_by(ProductTagLink.tag_code)
        )
    )
    return Product(
        slug=bike.slug,
        kind=cast(Kind, bike.kind),
        lifecycle=bike.lifecycle,
        provenance=bike.provenance,
        category=bike.category,
        brand_code=bike.brand_code,
        tags=tags,
        published=bike.lifecycle == "active",
        revision=bike.revision,
        translations={row.locale: Copy.model_validate(row) for row in copy},
        box_contents=MakerNote.model_validate(bike.box_contents)
        if bike.box_contents is not None
        else None,
        assembly=MakerNote.model_validate(bike.assembly)
        if bike.assembly is not None
        else None,
        stock=[
            Stock(sku=sku, store=store, available=available)
            for sku, store, available in db.execute(stock)
        ],
    )


@router.get("/products/{slug}")
def product(slug: str, db: Database, user: Operator, locale: Locale = "vi") -> Product:
    bike = db.scalar(select(CatalogueProduct).where(CatalogueProduct.slug == slug))
    if bike is None:
        raise HTTPException(404, "Product not found")
    return product_view(db, bike, user, locale)


def product_facts(db: Session, bike: CatalogueProduct) -> dict[AuditField, Any]:
    copy = {
        row.locale: row
        for row in db.scalars(
            select(ProductTranslation).where(ProductTranslation.product_id == bike.id)
        )
    }
    vi, en = copy.get("vi"), copy.get("en")
    tags = db.scalars(
        select(ProductTag)
        .join(ProductTagLink, ProductTagLink.tag_code == ProductTag.code)
        .where(ProductTagLink.product_id == bike.id)
        .order_by(ProductTag.code)
    ).all()
    return {
        "name_vi": vi and vi.name,
        "name_en": en and en.name,
        "description_vi": vi and vi.description,
        "description_en": en and en.description,
        "box_contents": bike.box_contents,
        "assembly": bike.assembly,
        "category": named(db.get_one(ProductCategory, bike.category)),
        "brand": bike.brand_code and db.get_one(Brand, bike.brand_code).name,
        "tags": {
            "vi": ", ".join(tag.name_vi for tag in tags),
            "en": ", ".join(tag.name_en for tag in tags),
        }
        if tags
        else None,
        "lifecycle": bike.lifecycle,
    }


Missing = Literal["names", "category", "sku", "price", "photo"]


def missing_for_sale(db: Session, bike: CatalogueProduct) -> list[Missing]:
    """What a product still needs before customers may see it."""
    names = db.scalars(
        select(ProductTranslation.name).where(ProductTranslation.product_id == bike.id)
    ).all()
    prices = db.scalars(
        select(Variant.price_vnd).where(
            Variant.product_id == bike.id, Variant.archived.is_(False)
        )
    ).all()
    photo = (
        catalogue_poster(bike)
        or db.scalar(
            select(ProductPhoto.id)
            .where(ProductPhoto.product_id == bike.id, ProductPhoto.retired.is_(False))
            .limit(1)
        )
        or db.scalar(
            select(ProductMedia.id)
            .where(
                ProductMedia.product_id == bike.id,
                ProductMedia.photo_reviewed_at.is_not(None),
            )
            .limit(1)
        )
    )
    ready: dict[Missing, bool] = {
        "names": len([name for name in names if name.strip()]) == 2,
        "category": not db.get_one(ProductCategory, bike.category).retired,
        "sku": bool(prices),
        "price": any(price is not None for price in prices),
        "photo": photo is not None,
    }
    return [name for name, done in ready.items() if not done]


def set_brand(db: Session, bike: CatalogueProduct, code: str | None) -> None:
    if code is not None and code != bike.brand_code:
        brand = db.get(Brand, code, with_for_update=True)
        if brand is None:
            raise HTTPException(404, detail={"code": "brand_not_found"})
        if brand.retired:
            raise HTTPException(409, detail={"code": "brand_retired"})
    bike.brand_code = code


def has_unrestored_sale(
    variant_id: SQLColumnExpression[int] | int,
) -> ColumnElement[bool]:
    return (
        select(StockMovement.variant_id)
        .where(StockMovement.variant_id == variant_id)
        .group_by(StockMovement.variant_id)
        .having(func.sum(StockMovement.physical_delta) < 0)
        .exists()
    )


def require_sale_ready(
    db: Session, product: CatalogueProduct, *, without_photo: bool = False
) -> None:
    if (
        product.provenance.get("pre_owned")
        and db.scalar(
            select(PreOwnedBike.id).where(
                PreOwnedBike.product_id == product.id,
                has_unrestored_sale(PreOwnedBike.variant_id),
            )
        )
        is not None
    ):
        raise HTTPException(409, detail={"code": "pre_owned_sold"})
    missing = missing_for_sale(db, product)
    if without_photo and "photo" in missing and not product.provenance.get("pre_owned"):
        missing.remove("photo")
    if missing:
        code = "no_photo" if missing == ["photo"] else "not_ready"
        raise HTTPException(422, detail={"code": code, "missing": missing})


def set_tags(db: Session, bike: CatalogueProduct, codes: list[str]) -> None:
    desired = set(codes)
    current = set(
        db.scalars(
            select(ProductTagLink.tag_code).where(ProductTagLink.product_id == bike.id)
        )
    )
    for tag_code in sorted(desired - current):
        tag = db.get(ProductTag, tag_code, with_for_update=True)
        if tag is None:
            raise HTTPException(404, detail={"code": "tag_not_found"})
        if tag.retired:
            raise HTTPException(409, detail={"code": "tag_retired"})
    removed = current - desired
    if removed:
        db.execute(
            delete(ProductTagLink).where(
                ProductTagLink.product_id == bike.id,
                ProductTagLink.tag_code.in_(removed),
            )
        )
    for tag_code in sorted(desired - current):
        db.add(ProductTagLink(product_id=bike.id, tag_code=tag_code))


@router.patch("/products/{slug}", dependencies=[Depends(require_origin)])
def edit_product(
    slug: str,
    data: ProductUpdate,
    db: Database,
    user: Operator,
    locale: Locale = "vi",
) -> Product:
    if user.role != "admin":
        raise HTTPException(403, "Administrator access required")
    bike = db.scalar(
        select(CatalogueProduct).where(CatalogueProduct.slug == slug).with_for_update()
    )
    if bike is None:
        raise HTTPException(404, "Product not found")
    if bike.revision != data.revision:
        raise HTTPException(409, detail={"code": "product_changed"})
    target, before = product_names(db, bike.id), product_facts(db, bike)
    if bike.kind != "bike" and (
        data.box_contents is not None or data.assembly is not None
    ):
        raise HTTPException(422, "Maker notes are for bikes only")
    notes = [note for note in (data.box_contents, data.assembly) if note is not None]
    if notes:
        today = database_time(db).astimezone(local_time).date()
        if any(note.accessed_on > today for note in notes):
            raise HTTPException(422, detail={"code": "maker_source_future"})
    if "box_contents" in data.model_fields_set:
        bike.box_contents = (
            data.box_contents.model_dump(mode="json")
            if data.box_contents is not None
            else None
        )
    if "assembly" in data.model_fields_set:
        bike.assembly = (
            data.assembly.model_dump(mode="json") if data.assembly is not None else None
        )
    for language, text in (("vi", data.vi), ("en", data.en)):
        row = db.get(ProductTranslation, (bike.id, language))
        if row is None:
            db.add(
                ProductTranslation(
                    product_id=bike.id, locale=language, **text.model_dump()
                )
            )
        else:
            row.name = text.name
            row.description = text.description
    if data.category is not None and data.category != bike.category:
        check_product_category(db, data.category, cast(Kind, bike.kind))
        bike.category = data.category
    if "brand_code" in data.model_fields_set:
        set_brand(db, bike, data.brand_code)
    if data.tags is not None:
        set_tags(db, bike, data.tags)
    publishing = data.lifecycle == "active" and bike.lifecycle != "active"
    if data.lifecycle is not None:
        bike.lifecycle = data.lifecycle
    bike.revision += 1
    db.flush()
    if publishing:
        require_sale_ready(db, bike, without_photo=data.without_photo)
    if bike.bike_id is not None:
        # The assistant suggests only bikes that this older row calls published.
        db.get_one(Bike, bike.bike_id).published = bike.lifecycle == "active"
    audit_change(
        db,
        user.id,
        "product.edit",
        subject_id=bike.id,
        target=target,
        changes=changed(before, product_facts(db, bike)),
    )
    result = product_view(db, bike, user, locale)
    db.commit()
    return result
