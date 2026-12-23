from datetime import datetime
from hashlib import sha256
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request, Response
from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator
from sqlalchemy import func, select

from tori.auth import current_user, require_origin
from tori.availability import on_show, sellable_quantity
from tori.checkout import (
    CartItem,
    CartView,
    QuoteRequest,
    StoreStock,
    conflict,
    goods_view,
    lock_login_user,
    quote_rate,
    quote_view,
)
from tori.db import Database
from tori.discounts import load_discounts
from tori.hardware_fit import Check, Decision, Interface, check_variant_pair
from tori.models import Inventory, Product, Setup, SetupItem, Store, User, Variant
from tori.rates import database_time

router = APIRouter()
max_setups = 50
PositiveInt = Annotated[int, Field(gt=0, le=2_147_483_647)]
SelectionText = Annotated[
    str, StringConstraints(min_length=1, max_length=128, pattern=r"^[^\x00]+$")
]
Availability = Literal["available", "sold_out", "withdrawn", "unknown"]


class Selection(BaseModel):
    model_config = ConfigDict(extra="forbid")

    sku: SelectionText
    quantity: PositiveInt = 1
    variant_revision: PositiveInt
    product_revision: PositiveInt
    mode: Literal["bike", "loose", "installed"]
    lot: SelectionText | None = None
    position: SelectionText | None = None
    interface: Interface | None = None
    evidence_id: PositiveInt | None = None

    @model_validator(mode="after")
    def valid_intent(self) -> "Selection":
        if self.mode == "installed":
            if self.quantity != 1 or self.position is None:
                raise ValueError("Installed selections need one unit and a position")
        elif (
            self.position is not None
            or self.interface is not None
            or self.evidence_id is not None
            or (self.mode == "bike" and self.quantity != 1)
        ):
            raise ValueError("Only installed selections specify a fit or position")
        return self


class SetupInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    items: list[Selection] = Field(min_length=1, max_length=20)

    @model_validator(mode="after")
    def one_build(self) -> "SetupInput":
        if sum(item.mode == "bike" for item in self.items) != 1:
            raise ValueError("Select exactly one catalogue bike")
        if len({item.sku for item in self.items}) != len(self.items):
            raise ValueError("Select each SKU once")
        mounts = [item.position for item in self.items if item.mode == "installed"]
        if len(set(mounts)) != len(mounts):
            raise ValueError("Select each installed position once")
        return self


class SavedSelection(Selection):
    variant_id: int
    product_id: int
    options: dict[str, str]
    fit_at_save: Decision | None


class CurrentSelection(BaseModel):
    sku: str
    availability: Availability
    revision_changed: bool
    variant_revision: int | None = None
    product_revision: int | None = None
    unit_vnd: int | None = None
    stock: list[StoreStock] = Field(default_factory=list)
    pair_fit: Decision | None = None
    mount_anchor_verified: Literal[False] = False


class SetupReceipt(BaseModel):
    id: UUID
    revision: int
    created_at: datetime
    items: list[SavedSelection]


class PickupEstimate(BaseModel):
    store_id: int
    currency: Literal["VND", "USD"]
    total_minor: int
    rate_id: int | None
    rate_stale: bool
    transfer_days: tuple[int, int] | None
    pickup_date_confirmed: Literal[False] = False


class ReopenedSetup(SetupReceipt):
    server_time: datetime
    current: list[CurrentSelection]
    pickup_estimate: PickupEstimate | None = None
    estimate_blockers: list[str]


def read_receipt(db: Database, setup: Setup) -> SetupReceipt:
    items = db.scalars(
        select(SetupItem.selection)
        .where(SetupItem.setup_id == setup.id)
        .order_by(SetupItem.position)
    )
    return SetupReceipt(
        id=setup.id,
        revision=setup.revision,
        created_at=setup.created_at,
        items=[SavedSelection.model_validate(item) for item in items],
    )


def current_goods(
    db: Database, selections: list[Selection]
) -> tuple[dict[str, tuple[Variant, Product]], list[CartItem]]:
    by_sku = {item.sku: item for item in selections}
    rows = list(
        db.execute(
            select(Variant, Product, Inventory, sellable_quantity())
            .join(Product, Variant.product_id == Product.id)
            .outerjoin(Inventory, Inventory.variant_id == Variant.id)
            .where(Variant.sku.in_(by_sku), on_show())
            .order_by(Variant.sku, Inventory.store_id, Inventory.lot)
        ).tuples()
    )
    return {
        variant.sku: (variant, product) for variant, product, _, _ in rows
    }, goods_view(
        (by_sku[variant.sku].quantity, variant, product, stock, available, None, None)
        for variant, product, stock, available in rows
        if stock is None or by_sku[variant.sku].lot in (None, stock.lot)
    )


def active(variant: Variant, product: Product) -> bool:
    return product.lifecycle == "active" and not variant.archived


def pair_fit(
    db: Database,
    bike: Selection,
    item: Selection,
    variants: dict[str, tuple[Variant, Product]],
) -> Decision | None:
    if item.mode != "installed":
        return None
    host = variants.get(bike.sku)
    attachment = variants.get(item.sku)
    if not host or not attachment or not active(*host) or not active(*attachment):
        return Decision(result="unknown", reason="distinct_active_variants_required")
    if item.interface is None:
        return Decision(result="unknown", reason="mount_interface_unverified")
    return check_variant_pair(
        db,
        Check(
            host_sku=bike.sku,
            attachment_sku=item.sku,
            interface=item.interface,
            host_lot=bike.lot,
            attachment_lot=item.lot,
        ),
        host[0],
        attachment[0],
    )


@router.post("/setups", status_code=201, dependencies=[Depends(require_origin)])
def save_setup(
    data: SetupInput,
    request: Request,
    response: Response,
    db: Database,
    idempotency_key: Annotated[UUID, Header()],
) -> SetupReceipt:
    response.headers["Cache-Control"] = "no-store"
    with db.begin():
        user = lock_login_user(request, db)
        if user is None:
            raise HTTPException(401, detail={"code": "session_required"})
        digest = sha256(data.model_dump_json().encode()).hexdigest()
        setup = db.scalar(
            select(Setup).where(
                Setup.user_id == user.id, Setup.request_key == idempotency_key
            )
        )
        if setup is not None:
            if setup.request_digest != digest:
                raise conflict("idempotency_payload_changed")
            return read_receipt(db, setup)
        saved_setups = db.scalar(
            select(func.count()).select_from(Setup).where(Setup.user_id == user.id)
        )
        if (saved_setups or 0) >= max_setups:
            raise conflict("setup_limit")
        variants, _ = current_goods(db, data.items)
        bike = next(item for item in data.items if item.mode == "bike")
        saved = []
        for item in data.items:
            current = variants.get(item.sku)
            if current is None or not active(*current):
                raise conflict("selection_unavailable", sku=item.sku)
            variant, product = current
            if (product.kind == "bike") != (item.mode == "bike"):
                raise HTTPException(
                    422, detail={"code": "invalid_selection_kind", "sku": item.sku}
                )
            if (
                variant.revision != item.variant_revision
                or product.revision != item.product_revision
            ):
                raise conflict(
                    "selection_changed",
                    sku=item.sku,
                    variant_revision=variant.revision,
                    product_revision=product.revision,
                )
            fit = pair_fit(db, bike, item, variants)
            if fit is not None and fit.evidence_id != item.evidence_id:
                raise conflict("fit_evidence_changed", sku=item.sku)
            saved.append(
                SavedSelection(
                    **item.model_dump(),
                    variant_id=variant.id,
                    product_id=product.id,
                    options=variant.options,
                    fit_at_save=fit,
                )
            )
        setup = Setup(
            user_id=user.id, request_key=idempotency_key, request_digest=digest
        )
        db.add(setup)
        db.flush()
        db.add_all(
            SetupItem(
                setup_id=setup.id,
                position=index,
                selection=item.model_dump(mode="json"),
            )
            for index, item in enumerate(saved)
        )
        return SetupReceipt(
            id=setup.id,
            revision=setup.revision,
            created_at=setup.created_at,
            items=saved,
        )


@router.get("/setups/{setup_id}")
def reopen_setup(
    setup_id: UUID,
    db: Database,
    user: Annotated[User, Depends(current_user)],
    pickup_store_id: Annotated[PositiveInt | None, Query()] = None,
    locale: Literal["vi", "en"] = "vi",
) -> ReopenedSetup:
    setup = db.scalar(
        select(Setup).where(Setup.id == setup_id, Setup.user_id == user.id)
    )
    if setup is None:
        raise HTTPException(
            404,
            detail={"code": "setup_not_found"},
            headers={"Cache-Control": "no-store"},
        )
    if pickup_store_id is not None and db.get(Store, pickup_store_id) is None:
        raise HTTPException(422, detail={"code": "unknown_store"})
    receipt = read_receipt(db, setup)
    variants, goods = current_goods(db, list(receipt.items))
    by_sku = {item.sku: item for item in goods}
    stores = set(db.scalars(select(Store.id)))
    bike = next(item for item in receipt.items if item.mode == "bike")
    current = []
    blockers = set()
    for saved in receipt.items:
        pair = variants.get(saved.sku)
        fit = pair_fit(db, bike, saved, variants)
        if saved.mode == "installed":
            blockers.add("installation_not_quoted")
        if pair is None or pair[0].id != saved.variant_id or not active(*pair):
            current.append(
                CurrentSelection(
                    sku=saved.sku,
                    availability="withdrawn",
                    revision_changed=True,
                    pair_fit=fit,
                )
            )
            blockers.add("selection_withdrawn")
            continue
        variant, product = pair
        item = by_sku.get(saved.sku)
        stock = item.stock if item else []
        availability: Availability = "unknown"
        if sum(row.available for row in stock) >= saved.quantity:
            availability = "available"
        elif {row.store_id for row in stock} == stores and stores:
            availability = "sold_out"
        changed = (
            variant.revision != saved.variant_revision
            or product.revision != saved.product_revision
        )
        if changed:
            blockers.add("selection_changed")
        if availability != "available":
            blockers.add(
                "sold_out" if availability == "sold_out" else "stock_unconfirmed"
            )
        if variant.price_vnd is None:
            blockers.add("price_unverified")
        current.append(
            CurrentSelection(
                sku=saved.sku,
                availability=availability,
                revision_changed=changed,
                variant_revision=variant.revision,
                product_revision=product.revision,
                unit_vnd=variant.price_vnd,
                stock=stock,
                pair_fit=fit,
            )
        )
    if pickup_store_id is None:
        blockers.add("pickup_store_required")
    now = database_time(db)
    estimate = None
    if pickup_store_id is not None and not blockers:
        data = QuoteRequest(
            checkout_id=setup.id,
            revision=setup.revision,
            locale=locale,
            pickup_store_id=pickup_store_id,
        )
        cart = CartView(
            checkout_id=setup.id, revision=setup.revision, server_time=now, lines=goods
        )
        try:
            offer = quote_view(
                data,
                cart,
                quote_rate(db, locale, now),
                [],
                [],
                load_discounts(db, []),
                now,
                [],
            )
        except HTTPException as exc:
            detail = exc.detail
            code = detail.get("code") if isinstance(detail, dict) else None
            if not isinstance(code, str) or (
                exc.status_code != 409 and code != "exchange_rate_unavailable"
            ):
                raise
            blockers.add(code)
        else:
            estimate = PickupEstimate(
                store_id=pickup_store_id,
                currency=offer.currency,
                total_minor=offer.total_minor,
                rate_id=offer.rate_id,
                rate_stale=offer.rate_stale,
                transfer_days=offer.transfer_days,
            )
    return ReopenedSetup(
        **receipt.model_dump(),
        server_time=now,
        current=current,
        pickup_estimate=estimate,
        estimate_blockers=sorted(blockers),
    )
