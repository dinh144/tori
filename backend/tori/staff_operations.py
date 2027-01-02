import os
from typing import Annotated, Literal
from urllib.parse import urlsplit
from uuid import UUID

from fastapi import APIRouter, HTTPException, Path, Query, Request, Response
from pydantic import (
    AnyHttpUrl,
    BaseModel,
    Field,
    StringConstraints,
    UrlConstraints,
    field_validator,
)
from sqlalchemy import (
    ColumnElement,
    Text,
    and_,
    case,
    cast,
    delete,
    func,
    or_,
    select,
    text,
    update,
)
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from tori.accents import fold, folded
from tori.account_security import require_recent_sign_in
from tori.admin_audit import (
    AuditField,
    audit_change,
    changed,
    product_names,
    store_names,
)
from tori.auth import clear_two_step_code_attempts
from tori.availability import sellable_quantity, sellable_variant
from tori.checkout import conflict
from tori.db import Database
from tori.fulfilment import mutation, require_store, staff_user
from tori.models import (
    CaptureDecision,
    DeskRoleChange,
    DeskStockMovement,
    Inventory,
    MailProof,
    Order,
    OrderClaim,
    Payment,
    PreOwnedBike,
    Product,
    ProductTranslation,
    Refund,
    StaffInvite,
    StockMovement,
    Store,
    TwoStepFactor,
    User,
    Variant,
)
from tori.models import Session as LoginSession
from tori.order_access import account_deleted
from tori.revenue import is_demo_sale
from tori.two_step import enabled_factor, end_challenges

router = APIRouter(prefix="/admin")
Reason = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=1000)
]
Lot = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)
]
Role = Literal["customer", "staff", "admin"]


class DeskStore(BaseModel):
    id: int
    name_vi: str
    name_en: str
    address: str | None
    map_url: str | None


class StoreDetailsUpdate(BaseModel):
    address: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)
    ]
    map_url: Annotated[AnyHttpUrl, UrlConstraints(max_length=2000)] | None = None

    @field_validator("map_url")
    @classmethod
    def allowed_map_url(cls, value: AnyHttpUrl | None) -> AnyHttpUrl | None:
        if value is None:
            return None
        parsed = urlsplit(str(value))
        host = (parsed.hostname or "").lower()
        allowed = parsed.scheme == "https" and (
            host in {"maps.app.goo.gl", "maps.google.com", "www.openstreetmap.org"}
            or (host == "www.google.com" and parsed.path.startswith("/maps/"))
        )
        if not allowed:
            raise ValueError("Map link must point to a supported map service")
        return value


# Below what the column holds: goods sold before can always come back.
most_on_hand = 2_000_000_000


@router.get("/desk-stores")
def stores(request: Request, response: Response, db: Database) -> list[DeskStore]:
    response.headers["Cache-Control"] = "no-store"
    with db.begin():
        actor = staff_user(request, db)
        query = select(Store).order_by(Store.id)
        if actor.store_id is not None:
            query = query.where(Store.id == actor.store_id)
        return [
            DeskStore(
                id=row.id,
                name_vi=row.name_vi,
                name_en=row.name_en,
                address=row.address,
                map_url=row.map_url,
            )
            for row in db.scalars(query)
        ]


@router.put("/stores/{store_id}", dependencies=mutation)
def update_store(
    store_id: int,
    data: StoreDetailsUpdate,
    request: Request,
    response: Response,
    db: Database,
) -> DeskStore:
    response.headers["Cache-Control"] = "no-store"
    with db.begin():
        actor = staff_user(request, db, admin_only=True)
        if not 0 < store_id <= 2_147_483_647:
            raise HTTPException(404, detail={"code": "unknown_store"})
        store = db.get(Store, store_id, with_for_update=True)
        if store is None:
            raise HTTPException(404, detail={"code": "unknown_store"})
        before: dict[AuditField, str | None] = {
            "address": store.address,
            "map_url": store.map_url,
        }
        store.address = data.address
        store.map_url = str(data.map_url) if data.map_url else None
        audit_change(
            db,
            actor.id,
            "store.update",
            store_id=store.id,
            changes=changed(
                before, {"address": store.address, "map_url": store.map_url}
            ),
        )
        return DeskStore(
            id=store.id,
            name_vi=store.name_vi,
            name_en=store.name_en,
            address=store.address,
            map_url=store.map_url,
        )


class DeskStock(BaseModel):
    sku: str
    lot: str
    on_hand: int
    held: int
    revision: int


class DeskLot(DeskStock):
    name: str | None
    options: dict[str, str]


Locale = Literal["vi", "en"]
StockLevel = Literal["zero", "low", "unrecorded", "available"]


class StockBalance(BaseModel):
    sku: str
    name: str | None
    options: dict[str, str]
    sellable: int | None
    level: StockLevel


class StockBalances(BaseModel):
    low_threshold: int
    items: list[StockBalance]


@router.get("/stock-balances/{store_id}")
def stock_balances(
    store_id: Annotated[int, Path(gt=0, le=2_147_483_647)],
    request: Request,
    response: Response,
    db: Database,
    level: StockLevel | None = None,
    term: Annotated[str, Query(max_length=200)] = "",
    locale: Locale = "vi",
    offset: Annotated[int, Query(ge=0, le=2_147_483_647)] = 0,
) -> StockBalances:
    response.headers["Cache-Control"] = "no-store"
    with db.begin():
        require_store(staff_user(request, db), store_id)
        if db.get(Store, store_id) is None:
            raise HTTPException(404, detail={"code": "stock_not_found"})
        threshold = int(os.environ.get("TORI_LOW_STOCK_THRESHOLD", "0"))
        if threshold < 0:
            raise ValueError("TORI_LOW_STOCK_THRESHOLD must be non-negative")
        sellable = func.sum(sellable_quantity())
        balances_query = (
            select(
                Variant.sku.label("sku"),
                ProductTranslation.name,
                Variant.options,
                sellable.label("sellable"),
                case(
                    (sellable.is_(None), "unrecorded"),
                    (sellable == 0, "zero"),
                    (sellable <= threshold, "low"),
                    else_="available",
                ).label("level"),
            )
            .join(Product, Product.id == Variant.product_id)
            .outerjoin(
                ProductTranslation,
                and_(
                    ProductTranslation.product_id == Variant.product_id,
                    ProductTranslation.locale == locale,
                ),
            )
            .outerjoin(
                Inventory,
                and_(
                    Inventory.variant_id == Variant.id, Inventory.store_id == store_id
                ),
            )
            .where(sellable_variant())
            .group_by(Variant.id, ProductTranslation.name)
        )
        if term:
            balances_query = balances_query.where(
                or_(
                    Variant.sku.icontains(term, autoescape=True),
                    folded(cast(ProductTranslation.name, Text)).contains(
                        fold(term), autoescape=True
                    ),
                )
            )
        balances = balances_query.subquery()
        query = select(balances)
        if level is not None:
            query = query.where(balances.c.level == level)
        return StockBalances(
            low_threshold=threshold,
            items=[
                StockBalance(
                    sku=sku, name=name, options=options, sellable=count, level=label
                )
                for sku, name, options, count, label in db.execute(
                    query.order_by(balances.c.sku).offset(offset).limit(50)
                )
            ],
        )


@router.get("/stock/{store_id}")
def stock(
    store_id: Annotated[int, Path(gt=0, le=2_147_483_647)],
    request: Request,
    response: Response,
    db: Database,
    sku: Annotated[str | None, Query(max_length=200)] = None,
    locale: Locale = "vi",
    offset: Annotated[int, Query(ge=0, le=2_147_483_647)] = 0,
) -> list[DeskLot]:
    response.headers["Cache-Control"] = "no-store"
    with db.begin():
        require_store(staff_user(request, db), store_id)
        query = (
            select(Inventory, Variant.sku, ProductTranslation.name, Variant.options)
            .join(Variant, Variant.id == Inventory.variant_id)
            .outerjoin(
                ProductTranslation,
                and_(
                    ProductTranslation.product_id == Variant.product_id,
                    ProductTranslation.locale == locale,
                ),
            )
            .where(Inventory.store_id == store_id)
        )
        if sku:
            query = query.where(Variant.sku == sku)
        return [
            DeskLot(**stock_view(row, code).model_dump(), name=name, options=options)
            for row, code, name, options in db.execute(
                query.order_by(Variant.sku, Inventory.lot).offset(offset).limit(50)
            )
        ]


def stock_view(row: Inventory, sku: str) -> DeskStock:
    return DeskStock(
        sku=sku, lot=row.lot, on_hand=row.on_hand, held=row.held, revision=row.revision
    )


class StockEdit(BaseModel):
    sku: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)
    ]
    lot: Lot
    action: Literal["receive", "adjust"]
    delta: int = Field(ge=-2_147_483_647, le=2_147_483_647)
    revision: int = Field(ge=0, le=2_147_483_647)
    reason: Reason


def pre_owned_stock_error(
    db: Session, variant_id: int, changes: list[tuple[int, int]]
) -> str | None:
    resale_store = db.scalar(
        select(PreOwnedBike.store_id).where(PreOwnedBike.variant_id == variant_id)
    )
    if resale_store is None:
        return None
    if any(store != resale_store and delta > 0 for store, delta in changes):
        return "pre_owned_single_unit"
    on_hand = (
        db.scalar(
            select(func.coalesce(func.sum(Inventory.on_hand), 0)).where(
                Inventory.variant_id == variant_id
            )
        )
        or 0
    )
    if on_hand + sum(delta for _, delta in changes) > 1:
        return "pre_owned_single_unit"
    if any(delta > 0 for _, delta in changes):
        sold = db.scalar(
            select(func.sum(StockMovement.physical_delta)).where(
                StockMovement.variant_id == variant_id
            )
        )
        if sold is not None and sold < 0:
            return "pre_owned_return_required"
    return None


@router.post("/stock/{store_id}", dependencies=mutation)
def change_stock(
    store_id: Annotated[int, Path(gt=0, le=2_147_483_647)],
    data: StockEdit,
    request: Request,
    response: Response,
    db: Database,
) -> DeskStock:
    response.headers["Cache-Control"] = "no-store"
    with db.begin():
        actor = staff_user(request, db)
        require_store(actor, store_id)
        variant = db.scalar(
            select(Variant).where(Variant.sku == data.sku).with_for_update()
        )
        if variant is None or db.get(Store, store_id) is None:
            raise HTTPException(404, detail={"code": "stock_not_found"})
        if data.delta == 0 or data.action == "receive" and data.delta < 0:
            raise HTTPException(422, detail={"code": "invalid_stock_delta"})
        if data.revision == 0 and data.action == "receive":
            created = db.scalar(
                insert(Inventory)
                .values(store_id=store_id, variant_id=variant.id, lot=data.lot)
                .on_conflict_do_nothing()
                .returning(Inventory.revision)
            )
            if created is None:
                raise conflict("stock_changed")
        row = db.get(Inventory, (store_id, variant.id, data.lot), with_for_update=True)
        if row is None:
            raise HTTPException(404, detail={"code": "stock_not_found"})
        if row.revision != (data.revision or 1):
            raise conflict("stock_changed")
        if data.revision == 0 and data.action != "receive":
            raise conflict("stock_changed")
        next_count = row.on_hand + data.delta
        if not row.held <= next_count <= most_on_hand:
            raise conflict("stock_outside_bounds")
        error = pre_owned_stock_error(db, variant.id, [(store_id, data.delta)])
        if error is not None:
            raise conflict(error)
        before, row.on_hand = row.on_hand, next_count
        row.revision += 1
        db.add(
            DeskStockMovement(
                store_id=store_id,
                variant_id=variant.id,
                lot=row.lot,
                revision=row.revision,
                actor_id=actor.id,
                action=data.action,
                delta=data.delta,
                reason=data.reason,
            )
        )
        audit_change(
            db,
            actor.id,
            "stock.receive" if data.action == "receive" else "stock.adjust",
            subject_id=variant.id,
            store_id=store_id,
            target=product_names(db, variant.product_id, variant.sku),
            changes={"on_hand": [before, next_count], "lot": [row.lot]},
            reason_ref=f"stock:{row.revision}:{row.lot}",
        )
        return stock_view(row, data.sku)


class DeskUser(BaseModel):
    id: UUID
    email: str
    role: str
    store_id: int | None
    active: bool
    two_step_enabled: bool = False


def user_view(user: User, two_step_enabled: bool = False) -> DeskUser:
    return DeskUser(
        id=user.id,
        email=user.email,
        role=user.role,
        store_id=user.store_id,
        active=user.active,
        two_step_enabled=two_step_enabled,
    )


@router.get("/users")
def users(
    request: Request,
    response: Response,
    db: Database,
    offset: Annotated[int, Query(ge=0, le=2_147_483_647)] = 0,
    q: Annotated[str, Query(max_length=320)] = "",
) -> list[DeskUser]:
    response.headers["Cache-Control"] = "no-store"
    with db.begin():
        staff_user(request, db, admin_only=True)
        query = (
            select(User, TwoStepFactor.last_accepted_step.is_not(None))
            .outerjoin(TwoStepFactor, TwoStepFactor.user_id == User.id)
            .order_by(User.email, User.id)
            .offset(offset)
            .limit(25)
        )
        if term := q.strip():
            # An account has no name of its own; its orders hold the customer's.
            name = folded(Order.snapshot["contact"]["name"].astext)
            named = name.contains(fold(term), autoescape=True)
            query = query.where(
                or_(
                    User.email.icontains(term, autoescape=True),
                    User.id.in_(select(Order.principal).where(named)),
                    User.id.in_(select(OrderClaim.user_id).join(Order).where(named)),
                )
            )
        return [user_view(row, enabled) for row, enabled in db.execute(query)]


def access_turn(db: Session) -> None:
    """Who may work here changes one at a time: first this turn, then any user row."""
    db.execute(text("SELECT pg_advisory_xact_lock(15021, 20)"))


def require_staff_store(db: Session, role: str, store_id: int | None) -> None:
    if (role == "staff") != (store_id is not None) or (
        store_id is not None and db.get(Store, store_id) is None
    ):
        raise HTTPException(422, detail={"code": "invalid_staff_store"})


def require_may_grant(request: Request, db: Session, actor: User) -> None:
    """Taking access away stays quick; handing it out needs the password just now."""
    # A Google or Facebook sign-in never counts: a first password must come first.
    if actor.password_hash is None:
        raise conflict("password_not_set")
    require_recent_sign_in(request, db)


def end_invites(db: Session, which: ColumnElement[bool]) -> list[UUID]:
    """The caller has the turn. Returns the open ones that ended."""
    return list(
        db.scalars(
            update(MailProof)
            .where(
                MailProof.id == StaffInvite.proof_id,
                MailProof.used_at.is_(None),
                MailProof.expires_at > func.clock_timestamp(),
                which,
            )
            .values(used_at=func.clock_timestamp())
            .returning(MailProof.id)
        )
    )


def end_invites_of(db: Session, user: User) -> None:
    """Those they sent, and those to them, which would give a role back later."""
    end_invites(
        db,
        or_(
            StaffInvite.invited_by == user.id,
            MailProof.email == user.email.lower(),
        ),
    )


class RoleEdit(BaseModel):
    role: Role
    store_id: int | None = Field(default=None, gt=0, le=2_147_483_647)
    previous_role: Role
    previous_store_id: int | None = Field(default=None, gt=0, le=2_147_483_647)
    reason: Reason


@router.put("/users/{user_id}/role", dependencies=mutation)
def change_role(
    user_id: UUID, data: RoleEdit, request: Request, response: Response, db: Database
) -> DeskUser:
    response.headers["Cache-Control"] = "no-store"
    with db.begin():
        access_turn(db)
        actor = staff_user(request, db, admin_only=True)
        if user_id == actor.id:
            raise conflict("cannot_change_own_role")
        row = db.get(User, user_id, with_for_update=True)
        if row is None:
            raise HTTPException(404, detail={"code": "user_not_found"})
        if account_deleted(db, row.id):
            raise conflict("account_deleted")
        if (row.role, row.store_id) != (data.previous_role, data.previous_store_id):
            raise conflict("role_changed")
        # A locked account keeps its role or becomes an ordinary customer.
        if not row.active and (row.role == "customer" or data.role != "customer"):
            raise conflict("account_locked")
        if row.role == data.role and row.store_id == data.store_id:
            return user_view(row, enabled_factor(db, row) is not None)
        require_staff_store(db, data.role, data.store_id)
        # Out of a lock it opens the account again, as an unlock does.
        if data.role != "customer" or not row.active:
            require_may_grant(request, db, actor)
        change = DeskRoleChange(
            user_id=row.id,
            actor_id=actor.id,
            previous_role=row.role,
            previous_store_id=row.store_id,
            role=data.role,
            store_id=data.store_id,
            reason=data.reason,
        )
        db.add(change)
        db.flush()
        was_active, row.active = row.active, True
        row.role, row.store_id = data.role, data.store_id
        audit_change(
            db,
            actor.id,
            "role.change",
            subject_id=row.id,
            store_id=row.store_id,
            changes=changed(
                {
                    "role": change.previous_role,
                    "store": store_names(db, change.previous_store_id),
                    "active": was_active,
                },
                {
                    "role": row.role,
                    "store": store_names(db, row.store_id),
                    "active": row.active,
                },
            ),
            reason_ref=f"role:{change.id}",
        )
        if row.role == "customer":
            db.execute(delete(TwoStepFactor).where(TwoStepFactor.user_id == row.id))
        else:
            end_challenges(db, row.id)
        db.execute(delete(LoginSession).where(LoginSession.user_id == row.id))
        end_invites_of(db, row)
        return user_view(row, enabled_factor(db, row) is not None)


class LockEdit(BaseModel):
    locked: bool
    reason: Reason


class TwoStepReset(BaseModel):
    reason: Reason


@router.post("/users/{user_id}/two-step/reset", status_code=204, dependencies=mutation)
def reset_staff_two_step(
    user_id: UUID, data: TwoStepReset, request: Request, db: Database
) -> Response:
    with db.begin():
        access_turn(db)
        actor = staff_user(request, db, admin_only=True)
        require_may_grant(request, db, actor)
        user = db.get(User, user_id, with_for_update=True)
        if user is None or user.role != "staff":
            raise HTTPException(404, {"code": "staff_not_found"})
        factor = db.get(TwoStepFactor, user.id)
        if factor is None or factor.last_accepted_step is None:
            raise conflict("two_step_not_enabled")
        end_challenges(db, user.id)
        db.delete(factor)
        clear_two_step_code_attempts(db, user.id)
        db.execute(delete(LoginSession).where(LoginSession.user_id == user.id))
        change = DeskRoleChange(
            user_id=user.id,
            actor_id=actor.id,
            previous_role=user.role,
            previous_store_id=user.store_id,
            role=user.role,
            store_id=user.store_id,
            reason=data.reason,
        )
        db.add(change)
        db.flush()
        audit_change(
            db,
            actor.id,
            "staff.two_step_reset",
            subject_id=user.id,
            store_id=user.store_id,
            reason_ref=f"role:{change.id}",
        )
    return Response(status_code=204, headers={"Cache-Control": "no-store"})


@router.put("/users/{user_id}/lock", dependencies=mutation)
def lock_user(
    user_id: UUID, data: LockEdit, request: Request, response: Response, db: Database
) -> DeskUser:
    """Whoever locks stays an active administrator, so there is always one."""
    response.headers["Cache-Control"] = "no-store"
    with db.begin():
        access_turn(db)
        actor = staff_user(request, db, admin_only=True)
        if user_id == actor.id:
            raise conflict("cannot_lock_self")
        row = db.get(User, user_id, with_for_update=True)
        if row is None:
            raise HTTPException(404, detail={"code": "user_not_found"})
        if row.role == "customer":
            raise conflict("not_staff")
        if row.active is not data.locked:
            return user_view(row, enabled_factor(db, row) is not None)
        if not data.locked:
            require_may_grant(request, db, actor)
        # The same role before and after: the row holds the reason, and a deletion
        # of the account clears it there.
        change = DeskRoleChange(
            user_id=row.id,
            actor_id=actor.id,
            previous_role=row.role,
            previous_store_id=row.store_id,
            role=row.role,
            store_id=row.store_id,
            reason=data.reason,
        )
        db.add(change)
        db.flush()
        row.active = not data.locked
        audit_change(
            db,
            actor.id,
            "staff.lock" if data.locked else "staff.unlock",
            subject_id=row.id,
            store_id=row.store_id,
            changes={"active": [data.locked, row.active]},
            reason_ref=f"role:{change.id}",
        )
        end_challenges(db, row.id)
        db.execute(delete(LoginSession).where(LoginSession.user_id == row.id))
        if data.locked:
            end_invites_of(db, row)
        return user_view(row, enabled_factor(db, row) is not None)


class Revenue(BaseModel):
    currency: str
    captured_sales_minor: int
    settled_sale_refunds_minor: int
    net_minor: int


def all_time_revenue(db: Session, demo: bool) -> list[Revenue]:
    refunds = (
        select(Refund.settlement_key, func.sum(Refund.amount_minor).label("amount"))
        .where(Refund.status == "succeeded")
        .group_by(Refund.settlement_key)
        .subquery()
    )
    totals = (
        select(
            Payment.currency,
            func.sum(CaptureDecision.amount_minor),
            func.coalesce(func.sum(refunds.c.amount), 0),
        )
        .join(CaptureDecision, CaptureDecision.order_id == Payment.order_id)
        .outerjoin(refunds, refunds.c.settlement_key == CaptureDecision.settlement_key)
        .where(CaptureDecision.outcome == "sale")
        .group_by(Payment.currency)
        .order_by(Payment.currency)
    )
    if not demo:
        totals = totals.where(~is_demo_sale())
    return [
        Revenue(
            currency=currency,
            captured_sales_minor=int(sales),
            settled_sale_refunds_minor=int(credits),
            net_minor=int(sales) - int(credits),
        )
        for currency, sales, credits in db.execute(totals)
    ]


@router.get("/revenue")
def revenue(
    request: Request, response: Response, db: Database, demo: bool = True
) -> list[Revenue]:
    response.headers["Cache-Control"] = "no-store"
    with db.begin():
        staff_user(request, db, admin_only=True)
        return all_time_revenue(db, demo)
