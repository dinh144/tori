from datetime import date, datetime
from decimal import Decimal
from typing import Any
from uuid import UUID, uuid4

from pydantic import JsonValue
from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    ColumnElement,
    Computed,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    LargeBinary,
    Numeric,
    Text,
    UniqueConstraint,
    Uuid,
    func,
    literal_column,
    text,
)
from sqlalchemy.dialects.postgresql import ARRAY, JSONB
from sqlalchemy.ext.hybrid import hybrid_property
from sqlalchemy.orm import Mapped, mapped_column, synonym

from tori.accents import _accents, _unaccented
from tori.db import Base
from tori.vectors import Embedding, Vector

# Account deletion writes this in place of personal text, and as the `request_digest`
# of the orders it has cleared.
removed = "[deleted]"


class AdminAuditEvent(Base):
    __tablename__ = "admin_audit_events"
    __table_args__ = (
        Index("ix_admin_audit_time", "occurred_at", "id"),
        Index("ix_admin_audit_actor_time", "actor_id", "occurred_at", "id"),
        Index("ix_admin_audit_action_time", "action", "occurred_at", "id"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    occurred_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    actor_id: Mapped[UUID] = mapped_column(Uuid)
    action: Mapped[str] = mapped_column(Text)
    subject_id: Mapped[str | None] = mapped_column(Text)
    store_id: Mapped[int | None]
    details: Mapped[dict[str, Any] | None] = mapped_column(JSONB(none_as_null=True))
    order_id: Mapped[UUID | None] = mapped_column(Uuid)
    # `changes` is NULL only in rows from before it was recorded.
    target: Mapped[dict[str, str] | None] = mapped_column(JSONB(none_as_null=True))
    changes: Mapped[dict[str, list[Any]] | None] = mapped_column(
        JSONB(none_as_null=True)
    )
    reason_ref: Mapped[str | None] = mapped_column(Text)


class Store(Base):
    __tablename__ = "stores"

    id: Mapped[int] = mapped_column(primary_key=True)
    code: Mapped[str] = mapped_column(Text, unique=True)
    name_vi: Mapped[str] = mapped_column(Text)
    name_en: Mapped[str] = mapped_column(Text)
    address: Mapped[str | None] = mapped_column(Text)
    map_url: Mapped[str | None] = mapped_column(Text)


class User(Base):
    __tablename__ = "users"
    __table_args__ = (
        CheckConstraint("role IN ('customer', 'staff', 'admin')", name="role"),
        CheckConstraint(
            "(role = 'staff') = (store_id IS NOT NULL)", name="staff_store"
        ),
        Index("uq_users_email_lower", text("lower(email)"), unique=True),
    )

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    email: Mapped[str] = mapped_column(Text)
    name: Mapped[str | None] = mapped_column(Text)
    phone: Mapped[str | None] = mapped_column(Text)
    password_hash: Mapped[str | None] = mapped_column(Text)
    email_verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    role: Mapped[str] = mapped_column(Text, server_default="customer")
    active: Mapped[bool] = mapped_column(server_default=text("true"))
    store_id: Mapped[int | None] = mapped_column(ForeignKey("stores.id"))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    # The customer agreed to suggestions from their own orders and bikes.
    personal_home: Mapped[bool] = mapped_column(server_default=text("false"))


class TwoStepFactor(Base):
    """A pending enrollment has no accepted time step."""

    __tablename__ = "two_step_factors"

    user_id: Mapped[UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    encrypted_secret: Mapped[bytes] = mapped_column(LargeBinary)
    last_accepted_step: Mapped[int | None] = mapped_column(BigInteger)
    recovery_hashes: Mapped[list[str]] = mapped_column(
        JSONB, server_default=text("'[]'::jsonb")
    )


class TwoStepChallenge(Base):
    __tablename__ = "two_step_challenges"

    token_hash: Mapped[bytes] = mapped_column(LargeBinary, primary_key=True)
    user_id: Mapped[UUID] = mapped_column(
        ForeignKey("two_step_factors.user_id", ondelete="CASCADE"), index=True
    )
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    password_proved: Mapped[bool]


class AssistantPreference(Base):
    """What a customer lets the assistant remember. The row is the switch: off has none."""

    __tablename__ = "assistant_preferences"
    __table_args__ = (
        CheckConstraint("height_cm BETWEEN 100 AND 250", name="height"),
        CheckConstraint("budget_vnd BETWEEN 100000 AND 1000000000", name="budget"),
    )

    user_id: Mapped[UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    height_cm: Mapped[int | None]
    budget_vnd: Mapped[int | None]


class AccountDeletion(Base):
    __tablename__ = "account_deletions"
    __table_args__ = (
        CheckConstraint(
            "(confirmed_at IS NULL) = (confirmed_by IS NULL) "
            "AND num_nonnulls(withdrawn_at, confirmed_at) <= 1",
            name="outcome",
        ),
        Index(
            "uq_account_deletions_open",
            "user_id",
            unique=True,
            postgresql_where=text("withdrawn_at IS NULL AND confirmed_at IS NULL"),
        ),
    )

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id"))
    requested_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.clock_timestamp()
    )
    withdrawn_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    confirmed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    confirmed_by: Mapped[UUID | None] = mapped_column(ForeignKey("users.id"))


class Identity(Base):
    __tablename__ = "identities"

    provider: Mapped[str] = mapped_column(Text, primary_key=True)
    subject: Mapped[str] = mapped_column(Text, primary_key=True)
    user_id: Mapped[UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True
    )


class Session(Base):
    __tablename__ = "sessions"

    token_hash: Mapped[bytes] = mapped_column(primary_key=True)
    user_id: Mapped[UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    role: Mapped[str] = mapped_column(Text)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    # Names the row to its owner; the token hash never leaves the server.
    id: Mapped[UUID] = mapped_column(
        Uuid, unique=True, server_default=func.gen_random_uuid()
    )
    browser: Mapped[str | None] = mapped_column(Text)
    system: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    last_used_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    # Set only by a password typed for this session. A provider can sign an open
    # browser in without asking, so its sessions are never a recent sign-in.
    proved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Bike(Base):
    __tablename__ = "bikes"
    __table_args__ = (CheckConstraint("revision > 0", name="revision"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    slug: Mapped[str] = mapped_column(Text, unique=True)
    category: Mapped[str] = mapped_column(Text, index=True)
    specs: Mapped[dict[str, Any]] = mapped_column(JSONB, server_default=text("'{}'"))
    published: Mapped[bool] = mapped_column(server_default=text("false"))
    demo: Mapped[bool] = mapped_column(server_default=text("false"))
    revision: Mapped[int] = mapped_column(server_default="1")


class ProductCategory(Base):
    __tablename__ = "product_categories"

    code: Mapped[str] = mapped_column(Text, primary_key=True)
    name_vi: Mapped[str] = mapped_column(Text)
    name_en: Mapped[str] = mapped_column(Text)
    retired: Mapped[bool] = mapped_column(server_default=text("false"))


class Brand(Base):
    __tablename__ = "brands"
    __table_args__ = (
        CheckConstraint("btrim(name) <> ''", name="name"),
        CheckConstraint("revision > 0", name="revision"),
        Index("uq_brands_name_lower", text("lower(name)"), unique=True),
    )

    code: Mapped[str] = mapped_column(Text, primary_key=True)
    name: Mapped[str] = mapped_column(Text)
    retired: Mapped[bool] = mapped_column(server_default=text("false"))
    revision: Mapped[int] = mapped_column(server_default="1")


class ProductTag(Base):
    __tablename__ = "product_tags"
    __table_args__ = (
        CheckConstraint("btrim(name_vi) <> ''", name="name_vi"),
        CheckConstraint("btrim(name_en) <> ''", name="name_en"),
        CheckConstraint("revision > 0", name="revision"),
    )

    code: Mapped[str] = mapped_column(Text, primary_key=True)
    name_vi: Mapped[str] = mapped_column(Text)
    name_en: Mapped[str] = mapped_column(Text)
    retired: Mapped[bool] = mapped_column(server_default=text("false"))
    revision: Mapped[int] = mapped_column(server_default="1")


class ProductTagLink(Base):
    __tablename__ = "product_tag_links"

    product_id: Mapped[int] = mapped_column(
        ForeignKey("products.id", ondelete="CASCADE"), primary_key=True
    )
    tag_code: Mapped[str] = mapped_column(
        ForeignKey("product_tags.code"), primary_key=True, index=True
    )


class Product(Base):
    __tablename__ = "products"
    __table_args__ = (
        UniqueConstraint("id", "bike_key"),
        CheckConstraint(
            "kind IN ('bike', 'accessory', 'helmet', 'part', 'tool', 'wear', 'electronics')",
            name="kind",
        ),
        CheckConstraint(
            "(kind = 'bike') = (bike_id IS NOT NULL)", name="bike_identity"
        ),
        CheckConstraint(
            "lifecycle IN ('draft', 'active', 'archived')", name="lifecycle"
        ),
        CheckConstraint("jsonb_typeof(specs) = 'object'", name="specs_object"),
        CheckConstraint("revision > 0", name="revision"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    slug: Mapped[str] = mapped_column(Text, unique=True)
    kind: Mapped[str] = mapped_column(Text)
    category: Mapped[str] = mapped_column(
        ForeignKey("product_categories.code"), index=True
    )
    brand_code: Mapped[str | None] = mapped_column(
        ForeignKey("brands.code"), index=True
    )
    bike_id: Mapped[int | None] = mapped_column(
        ForeignKey("bikes.id", ondelete="CASCADE"), unique=True
    )
    # The non-null key lets the composite foreign key check every variant.
    bike_key: Mapped[int] = mapped_column(
        BigInteger, Computed("coalesce(bike_id::bigint, -2147483649)")
    )
    specs: Mapped[dict[str, JsonValue]] = mapped_column(
        JSONB, server_default=text("'{}'")
    )
    provenance: Mapped[dict[str, JsonValue]] = mapped_column(
        JSONB, server_default=text("'{}'")
    )
    box_contents: Mapped[dict[str, JsonValue] | None] = mapped_column(
        JSONB(none_as_null=True)
    )
    assembly: Mapped[dict[str, JsonValue] | None] = mapped_column(
        JSONB(none_as_null=True)
    )
    lifecycle: Mapped[str] = mapped_column(Text, server_default="draft")
    revision: Mapped[int] = mapped_column(server_default="1")


class JournalPost(Base):
    __tablename__ = "journal_posts"
    __table_args__ = (
        CheckConstraint("state IN ('draft', 'published', 'archived')", name="state"),
        CheckConstraint("revision > 0", name="revision"),
        CheckConstraint(
            "(state = 'published') = (published_at IS NOT NULL)", name="publication"
        ),
        CheckConstraint(
            "state <> 'published' OR (btrim(title_vi) <> '' AND btrim(title_en) <> '' "
            "AND btrim(description_vi) <> '' AND btrim(description_en) <> '' "
            "AND btrim(body_vi) <> '' AND btrim(body_en) <> '')",
            name="published_copy",
        ),
    )

    slug: Mapped[str] = mapped_column(Text, primary_key=True)
    state: Mapped[str] = mapped_column(Text, server_default="draft")
    revision: Mapped[int] = mapped_column(server_default="1")
    title_vi: Mapped[str] = mapped_column(Text)
    description_vi: Mapped[str] = mapped_column(Text)
    body_vi: Mapped[str] = mapped_column(Text)
    title_en: Mapped[str] = mapped_column(Text)
    description_en: Mapped[str] = mapped_column(Text)
    body_en: Mapped[str] = mapped_column(Text)
    cover_product_id: Mapped[int | None] = mapped_column(
        ForeignKey("products.id", ondelete="SET NULL")
    )
    cover_url: Mapped[str | None] = mapped_column(Text)
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class ProductTranslation(Base):
    __tablename__ = "product_translations"
    __table_args__ = (CheckConstraint("locale IN ('vi', 'en')", name="locale"),)

    product_id: Mapped[int] = mapped_column(
        ForeignKey("products.id", ondelete="CASCADE"), primary_key=True
    )
    locale: Mapped[str] = mapped_column(Text, primary_key=True)
    name: Mapped[str] = mapped_column(Text)
    description: Mapped[str] = mapped_column(Text)


class ProductView(Base):
    """Page views of a product on one day. Nothing here points to a visitor."""

    __tablename__ = "product_views"
    __table_args__ = (CheckConstraint("views > 0", name="views"),)

    day: Mapped[date] = mapped_column(primary_key=True)
    product_id: Mapped[int] = mapped_column(
        ForeignKey("products.id", ondelete="CASCADE"), primary_key=True
    )
    # True for simulated views of the demo seed, which stand apart from real ones.
    demo: Mapped[bool] = mapped_column(primary_key=True, server_default=text("false"))
    views: Mapped[int]


class SearchMiss(Base):
    """Words that found nothing on one day. Nothing here points to who searched."""

    __tablename__ = "search_misses"
    __table_args__ = (CheckConstraint("times > 0", name="times"),)

    day: Mapped[date] = mapped_column(primary_key=True)
    # Folded: without case, accents and signs, so spellings count together.
    words: Mapped[str] = mapped_column(Text, primary_key=True)
    spelling: Mapped[str] = mapped_column(Text)
    times: Mapped[int]


class SizeRule(Base):
    __tablename__ = "size_rules"

    product_id: Mapped[int] = mapped_column(
        ForeignKey("products.id", ondelete="CASCADE"), primary_key=True
    )
    size: Mapped[str] = mapped_column(Text, primary_key=True)
    source_url: Mapped[str] = mapped_column(Text)
    chart_version: Mapped[str] = mapped_column(Text)
    region: Mapped[str] = mapped_column(Text)
    model_year: Mapped[int]
    verified_on: Mapped[date]
    bounds: Mapped[dict[str, Any]] = mapped_column(JSONB)


class ProductFinish(Base):
    __tablename__ = "product_finishes"
    __table_args__ = (
        CheckConstraint(
            "paint_hex IS NULL OR paint_hex ~ '^#[0-9A-Fa-f]{6}$'", name="paint_hex"
        ),
    )

    product_id: Mapped[int] = mapped_column(
        ForeignKey("products.id", ondelete="CASCADE"), primary_key=True
    )
    name: Mapped[str] = mapped_column(Text, primary_key=True)
    paint_hex: Mapped[str | None] = mapped_column(Text)


class Variant(Base):
    __tablename__ = "variants"
    __table_args__ = (
        ForeignKeyConstraint(
            ["product_id", "bike_key"], ["products.id", "products.bike_key"]
        ),
        ForeignKeyConstraint(
            ["product_id", "finish_name"],
            ["product_finishes.product_id", "product_finishes.name"],
        ),
        UniqueConstraint("bike_id", "size", "finish"),
        UniqueConstraint("product_id", "options"),
        CheckConstraint(
            "(bike_id IS NULL AND size IS NULL AND finish IS NULL) OR "
            "(bike_id IS NOT NULL AND size IS NOT NULL AND finish IS NOT NULL "
            "AND options = jsonb_build_object('size', size, 'finish', finish))",
            name="bike_options",
        ),
        CheckConstraint(
            "jsonb_typeof(options) = 'object' AND "
            """NOT jsonb_path_exists(options, '$.* ? (@.type() != "string")')""",
            name="option_map",
        ),
        CheckConstraint("price_vnd > 0", name="price_vnd"),
        CheckConstraint("weight_grams > 0", name="weight_grams"),
        CheckConstraint("revision > 0", name="revision"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    product_id: Mapped[int] = mapped_column(index=True)
    bike_id: Mapped[int | None] = mapped_column(ForeignKey("bikes.id"))
    bike_key: Mapped[int] = mapped_column(
        BigInteger, Computed("coalesce(bike_id::bigint, -2147483649)")
    )
    sku: Mapped[str] = mapped_column(Text, unique=True)
    # The maker's code on the box, as a scanner types it.
    barcode: Mapped[str | None] = mapped_column(Text, unique=True)
    size: Mapped[str | None] = mapped_column(Text)
    finish: Mapped[str | None] = mapped_column(Text)
    options: Mapped[dict[str, str]] = mapped_column(JSONB)
    finish_name: Mapped[str | None] = mapped_column(
        Text, Computed("options ->> 'finish'")
    )
    price_vnd: Mapped[int | None] = mapped_column(BigInteger)
    weight_grams: Mapped[int | None] = mapped_column(BigInteger)
    archived: Mapped[bool] = mapped_column(server_default=text("false"))
    revision: Mapped[int] = mapped_column(server_default="1")


class ProductMedia(Base):
    __tablename__ = "product_media"
    __table_args__ = (
        ForeignKeyConstraint(
            ["product_id", "finish_name"],
            ["product_finishes.product_id", "product_finishes.name"],
        ),
        UniqueConstraint(
            "product_id", "finish_name", "version", postgresql_nulls_not_distinct=True
        ),
        CheckConstraint(
            "reviewed_at IS NULL OR (glb_path IS NOT NULL AND photo_reviewed_at IS NOT NULL)",
            name="reviewed_model",
        ),
        CheckConstraint("btrim(poster_path) <> ''", name="still_required"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    product_id: Mapped[int] = mapped_column(
        ForeignKey("products.id", ondelete="CASCADE")
    )
    finish_name: Mapped[str | None] = mapped_column(Text)
    glb_path: Mapped[str | None] = mapped_column(Text)
    poster_path: Mapped[str] = mapped_column(Text)
    angle_paths: Mapped[list[str]] = mapped_column(JSONB)
    usdz_path: Mapped[str | None] = mapped_column(Text)
    reference_size: Mapped[str | None] = mapped_column(Text)
    version: Mapped[str] = mapped_column(Text)
    rights_record: Mapped[str] = mapped_column(Text)
    photo_reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class ProductPhoto(Base):
    __tablename__ = "product_photos"
    __table_args__ = (
        Index("ix_product_photos_gallery", "product_id", "position", "id"),
    )

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    product_id: Mapped[int] = mapped_column(ForeignKey("products.id"))
    position: Mapped[int]
    alt_vi: Mapped[str] = mapped_column(Text)
    alt_en: Mapped[str] = mapped_column(Text)
    retired: Mapped[bool] = mapped_column(server_default=text("false"))


class ProductVideo(Base):
    __tablename__ = "product_videos"
    __table_args__ = (
        CheckConstraint("provider IN ('self', 'youtube', 'vimeo')", name="provider"),
        CheckConstraint("btrim(source_url) <> ''", name="source_url"),
        CheckConstraint("btrim(embed_url) <> ''", name="embed_url"),
        CheckConstraint(
            "char_length(btrim(title_vi)) BETWEEN 1 AND 200", name="title_vi"
        ),
        CheckConstraint(
            "char_length(btrim(title_en)) BETWEEN 1 AND 200", name="title_en"
        ),
        CheckConstraint(
            "char_length(btrim(rights_record)) BETWEEN 1 AND 300", name="rights_record"
        ),
        CheckConstraint("revision > 0", name="revision"),
    )

    product_id: Mapped[int] = mapped_column(
        ForeignKey("products.id", ondelete="CASCADE"), primary_key=True
    )
    provider: Mapped[str] = mapped_column(Text)
    source_url: Mapped[str] = mapped_column(Text)
    embed_url: Mapped[str] = mapped_column(Text)
    title_vi: Mapped[str] = mapped_column(Text)
    title_en: Mapped[str] = mapped_column(Text)
    poster_path: Mapped[str | None] = mapped_column(Text)
    rights_record: Mapped[str] = mapped_column(Text)
    revision: Mapped[int] = mapped_column(server_default="1")
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


unverified_lot = "unverified"


class Inventory(Base):
    __tablename__ = "inventory"
    __table_args__ = (
        CheckConstraint("held >= 0 AND held <= on_hand", name="held_within_stock"),
        CheckConstraint("revision > 0", name="revision"),
        CheckConstraint("length(btrim(lot)) > 0", name="lot"),
    )

    store_id: Mapped[int] = mapped_column(ForeignKey("stores.id"), primary_key=True)
    variant_id: Mapped[int] = mapped_column(
        ForeignKey("variants.id"), primary_key=True, index=True
    )
    lot: Mapped[str] = mapped_column(
        Text, primary_key=True, server_default=unverified_lot
    )
    on_hand: Mapped[int] = mapped_column(server_default="0")
    held: Mapped[int] = mapped_column(server_default="0")
    revision: Mapped[int] = mapped_column(server_default="1")


class StockPairRevision(Base):
    __tablename__ = "stock_pair_revisions"

    store_id: Mapped[int] = mapped_column(
        ForeignKey("stores.id", ondelete="CASCADE"), primary_key=True
    )
    variant_id: Mapped[int] = mapped_column(
        ForeignKey("variants.id", ondelete="CASCADE"), primary_key=True, index=True
    )
    revision: Mapped[int] = mapped_column(BigInteger)


class LoginLimit(Base):
    __tablename__ = "login_limits"

    client: Mapped[str] = mapped_column(Text, primary_key=True)
    window_start: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    attempts: Mapped[int]


class GuestSession(Base):
    __tablename__ = "guest_sessions"

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    token_hash: Mapped[bytes] = mapped_column(unique=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    # Changes at sign-in and sign-out: the next person here starts a new conversation.
    conversation: Mapped[UUID] = mapped_column(
        Uuid, server_default=func.gen_random_uuid()
    )


class Checkout(Base):
    __tablename__ = "checkouts"
    __table_args__ = (
        CheckConstraint(
            "(user_id IS NULL) <> (guest_id IS NULL)", name="one_principal"
        ),
        Index(
            "uq_checkouts_current_user",
            "user_id",
            unique=True,
            postgresql_where=text("is_current"),
        ),
        Index(
            "uq_checkouts_current_guest",
            "guest_id",
            unique=True,
            postgresql_where=text("is_current"),
        ),
    )

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    user_id: Mapped[UUID | None] = mapped_column(ForeignKey("users.id"), index=True)
    guest_id: Mapped[UUID | None] = mapped_column(ForeignKey("guest_sessions.id"))
    is_current: Mapped[bool] = mapped_column(server_default=text("true"))


class Cart(Base):
    __tablename__ = "carts"
    __table_args__ = (CheckConstraint("revision > 0", name="revision"),)

    checkout_id: Mapped[UUID] = mapped_column(
        ForeignKey("checkouts.id"), primary_key=True
    )
    revision: Mapped[int] = mapped_column(server_default="1")


class Setup(Base):
    __tablename__ = "setups"
    __table_args__ = (UniqueConstraint("user_id", "request_key"),)

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    request_key: Mapped[UUID]
    request_digest: Mapped[str] = mapped_column(Text)
    revision: Mapped[int] = mapped_column(server_default="1")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class SetupItem(Base):
    __tablename__ = "setup_items"

    setup_id: Mapped[UUID] = mapped_column(
        ForeignKey("setups.id", ondelete="CASCADE"), primary_key=True
    )
    position: Mapped[int] = mapped_column(primary_key=True)
    selection: Mapped[dict[str, JsonValue]] = mapped_column(JSONB)


class CustomerAddress(Base):
    __tablename__ = "customer_addresses"
    __table_args__ = (
        CheckConstraint(
            "length(btrim(recipient_name)) > 0 "
            "AND length(btrim(phone)) > 0 "
            "AND length(btrim(locality)) > 0 "
            "AND length(btrim(street)) > 0",
            name="non_empty",
        ),
        Index(
            "uq_customer_addresses_default",
            "user_id",
            unique=True,
            postgresql_where=text("is_default"),
        ),
    )

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    user_id: Mapped[UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    label: Mapped[str | None] = mapped_column(Text)
    recipient_name: Mapped[str] = mapped_column(Text)
    phone: Mapped[str] = mapped_column(Text)
    locality: Mapped[str] = mapped_column(Text)
    ward: Mapped[str | None] = mapped_column(Text)
    street: Mapped[str] = mapped_column(Text)
    is_default: Mapped[bool] = mapped_column(server_default=text("false"))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class CartLine(Base):
    bike_unit_id: Mapped[UUID | None] = mapped_column(ForeignKey("order_units.id"))
    __tablename__ = "cart_lines"
    __table_args__ = (CheckConstraint("quantity > 0", name="quantity"),)

    checkout_id: Mapped[UUID] = mapped_column(
        ForeignKey("carts.checkout_id", ondelete="CASCADE"), primary_key=True
    )
    variant_id: Mapped[int] = mapped_column(ForeignKey("variants.id"), primary_key=True)
    quantity: Mapped[int]


class ExchangeRate(Base):
    __tablename__ = "exchange_rates"
    __table_args__ = (
        UniqueConstraint("source", "effective_on"),
        CheckConstraint(
            "vnd_per_usd > 0 AND vnd_per_usd < 'Infinity'::numeric",
            name="positive_rate",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    source: Mapped[str] = mapped_column(Text)
    effective_on: Mapped[date]
    vnd_per_usd: Mapped[Decimal] = mapped_column(Numeric)
    fetched_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.clock_timestamp()
    )


class Quote(Base):
    __tablename__ = "quotes"

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    checkout_id: Mapped[UUID] = mapped_column(ForeignKey("checkouts.id"), index=True)
    rate_id: Mapped[int | None] = mapped_column(ForeignKey("exchange_rates.id"))
    cart_revision: Mapped[int]
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    snapshot: Mapped[dict[str, Any]] = mapped_column(JSONB)


class RewardRule(Base):
    __tablename__ = "reward_rules"
    __table_args__ = (
        CheckConstraint(
            "num_nulls(earn_vnd, redeem_vnd, min_points, max_percent, max_vnd, "
            "expires_days) IN (0, 6)",
            name="all_terms",
        ),
        CheckConstraint(
            "earn_vnd > 0 AND redeem_vnd > 0 AND min_points > 0 AND max_vnd > 0 "
            "AND max_percent BETWEEN 1 AND 50 AND expires_days BETWEEN 1 AND 3650 "
            "AND redeem_vnd * 10 <= earn_vnd",
            name="terms",
        ),
    )
    version: Mapped[int] = mapped_column(primary_key=True)
    earn_vnd: Mapped[int | None] = mapped_column(BigInteger)
    redeem_vnd: Mapped[int | None] = mapped_column(BigInteger)
    min_points: Mapped[int | None]
    max_percent: Mapped[int | None]
    max_vnd: Mapped[int | None] = mapped_column(BigInteger)
    expires_days: Mapped[int | None]
    actor_id: Mapped[UUID] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.clock_timestamp()
    )


class RewardAccount(Base):
    __tablename__ = "reward_accounts"
    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id"), primary_key=True)
    # The customer asked for personal point offers.
    offers: Mapped[bool] = mapped_column(server_default=text("false"))


class PointOffer(Base):
    __tablename__ = "point_offers"
    __table_args__ = (
        CheckConstraint(
            "(rule = 'service_due' AND service_code IS NOT NULL AND min_vnd IS NULL) "
            "OR (rule = 'comeback' AND service_code IS NULL AND min_vnd IS NOT NULL "
            "AND min_vnd > 0)",
            name="rule",
        ),
        CheckConstraint(
            "after_days > 0 AND points > 0 AND starts_at < ends_at", name="terms"
        ),
        CheckConstraint(
            "used_points >= 0 AND used_points <= budget_points", name="budget"
        ),
    )
    id: Mapped[int] = mapped_column(primary_key=True)
    rule: Mapped[str] = mapped_column(Text)
    service_code: Mapped[str | None] = mapped_column(ForeignKey("services.code"))
    after_days: Mapped[int]
    min_vnd: Mapped[int | None] = mapped_column(BigInteger)
    points: Mapped[int]
    budget_points: Mapped[int]
    # The points of every claim: set aside for an open order, or booked.
    used_points: Mapped[int] = mapped_column(server_default="0")
    starts_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    ends_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    active: Mapped[bool]
    revision: Mapped[int] = mapped_column(server_default="1")


class PointClaim(Base):
    """One order of one customer that takes an offer; its terms are in the order."""

    __tablename__ = "point_claims"
    __table_args__ = (CheckConstraint("points > 0", name="points"),)
    offer_id: Mapped[int] = mapped_column(
        ForeignKey("point_offers.id"), primary_key=True
    )
    user_id: Mapped[UUID] = mapped_column(
        ForeignKey("reward_accounts.user_id"), primary_key=True
    )
    order_id: Mapped[UUID] = mapped_column(ForeignKey("orders.id"), unique=True)
    points: Mapped[int]


class RewardEntry(Base):
    __tablename__ = "reward_entries"
    __table_args__ = (
        CheckConstraint("(order_id IS NULL) = (kind = 'expire')", name="order_event"),
        CheckConstraint(
            "(kind = 'earn' AND points > 0 AND source IS NULL AND usable_at IS NOT NULL "
            "AND expires_at IS NOT NULL AND expires_at > usable_at) OR "
            "(source IS NOT NULL AND usable_at IS NULL AND expires_at IS NULL AND "
            "((kind IN ('redeem', 'expire', 'reverse') AND points < 0) OR "
            "(kind = 'restore' AND points > 0)))",
            name="entry",
        ),
    )
    key: Mapped[str] = mapped_column(Text, primary_key=True)
    user_id: Mapped[UUID] = mapped_column(
        ForeignKey("reward_accounts.user_id"), index=True
    )
    order_id: Mapped[UUID | None] = mapped_column(ForeignKey("orders.id"), index=True)
    source: Mapped[str | None] = mapped_column(
        ForeignKey("reward_entries.key"), index=True
    )
    kind: Mapped[str] = mapped_column(Text)
    points: Mapped[int] = mapped_column(BigInteger)
    usable_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.clock_timestamp()
    )

    @property
    def offer(self) -> bool:
        """Points of a personal offer, not of the money paid."""
        return (self.source or self.key).startswith("offer:")


class DeliveryLocality(Base):
    __tablename__ = "delivery_localities"
    code: Mapped[str] = mapped_column(Text, primary_key=True)
    name_vi: Mapped[str | None] = mapped_column(Text)
    name_en: Mapped[str | None] = mapped_column(Text)
    active: Mapped[bool] = mapped_column(server_default=text("true"))
    revision: Mapped[int] = mapped_column(server_default="1")


class DeliveryCoverage(Base):
    __tablename__ = "delivery_coverage"
    __table_args__ = (
        CheckConstraint(
            "fee_vnd >= 0 AND lead_days >= 0 AND revision > 0", name="terms"
        ),
    )
    locality: Mapped[str] = mapped_column(
        ForeignKey("delivery_localities.code"), primary_key=True
    )
    store_id: Mapped[int] = mapped_column(ForeignKey("stores.id"), primary_key=True)
    fee_vnd: Mapped[int] = mapped_column(BigInteger, server_default="0")
    lead_days: Mapped[int]
    revision: Mapped[int] = mapped_column(server_default="1")
    service_days: Mapped[list[int]] = mapped_column(
        JSONB, server_default=text("'[0,1,2,3,4,5,6]'")
    )
    active: Mapped[bool] = mapped_column(server_default=text("true"))


class PickupSlot(Base):
    __tablename__ = "pickup_slots"
    __table_args__ = (
        CheckConstraint("starts_at < ends_at AND capacity >= 0", name="bounds"),
    )
    id: Mapped[int] = mapped_column(primary_key=True)
    store_id: Mapped[int] = mapped_column(ForeignKey("stores.id"), index=True)
    starts_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    ends_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    capacity: Mapped[int]
    revision: Mapped[int] = mapped_column(server_default="1")
    closed: Mapped[bool] = mapped_column(server_default=text("false"))


order_search_columns = {
    "number": "id::text",
    "email": "snapshot['contact'] ->> 'email'",
    "phone": "snapshot['contact'] ->> 'phone'",
    "name": "translate(lower(normalize(snapshot['contact'] ->> 'name')), "
    f"'{_accents}', '{_unaccented}')",
    "digits": "regexp_replace(snapshot['contact'] ->> 'phone', '[^0-9]', '', 'g')",
}


class TillShift(Base):
    """The cash of one store from one count to the next."""

    __tablename__ = "till_shifts"
    __table_args__ = (
        CheckConstraint("opening_vnd >= 0 AND counted_vnd >= 0", name="counts"),
        CheckConstraint(
            "num_nulls(closed_by, closed_at, expected_vnd, counted_vnd) IN (0, 4)",
            name="closing",
        ),
        Index(
            "uq_till_shifts_open",
            "store_id",
            unique=True,
            postgresql_where=text("closed_at IS NULL"),
        ),
        Index("ix_till_shifts_store_time", "store_id", "opened_at"),
    )
    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    store_id: Mapped[int] = mapped_column(ForeignKey("stores.id"))
    # Never open to customers. The orders sold in this shift were collected in it, so
    # every reader, also of an older release, sees an ordinary collected pickup.
    slot_id: Mapped[int] = mapped_column(ForeignKey("pickup_slots.id"), unique=True)
    opened_by: Mapped[UUID] = mapped_column(ForeignKey("users.id"))
    opened_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    opening_vnd: Mapped[int] = mapped_column(BigInteger)
    closed_by: Mapped[UUID | None] = mapped_column(ForeignKey("users.id"))
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Kept as it was at closing; the difference is counted_vnd - expected_vnd.
    expected_vnd: Mapped[int | None] = mapped_column(BigInteger)
    counted_vnd: Mapped[int | None] = mapped_column(BigInteger)
    note: Mapped[str | None] = mapped_column(Text)


class Order(Base):
    __tablename__ = "orders"
    __table_args__ = (
        UniqueConstraint("principal", "request_key"),
        UniqueConstraint("checkout_id", "request_key"),
        CheckConstraint(
            "state IN ('pending', 'checking', 'kept', 'closed')", name="state"
        ),
        CheckConstraint(
            "currency IN ('VND', 'USD') AND total_minor >= 0", name="money"
        ),
        Index(
            "uq_orders_unresolved_checkout",
            "checkout_id",
            unique=True,
            postgresql_where=text("state IN ('pending', 'checking')"),
        ),
        Index(
            "uq_orders_kept_checkout",
            "checkout_id",
            unique=True,
            postgresql_where=text("state = 'kept'"),
        ),
        Index(
            "ix_orders_due",
            "deadline",
            "id",
            postgresql_where=text("state = 'pending'"),
        ),
        # The staff list, newest first.
        Index(
            "ix_orders_placed_at",
            text("order_placed_at(snapshot) DESC NULLS LAST"),
            "id",
        ),
        # What staff_desk.order_match searches, written as SQLAlchemy sends it.
        Index(
            "ix_orders_search",
            *(
                literal_column(part).label(name)
                for name, part in order_search_columns.items()
            ),
            postgresql_using="gin",
            postgresql_ops=dict.fromkeys(order_search_columns, "gin_trgm_ops"),
        ),
    )
    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    checkout_id: Mapped[UUID] = mapped_column(ForeignKey("checkouts.id"), index=True)
    quote_id: Mapped[UUID] = mapped_column(ForeignKey("quotes.id"))
    principal: Mapped[UUID] = mapped_column(Uuid)
    request_key: Mapped[str] = mapped_column(Text)
    request_digest: Mapped[str] = mapped_column(Text)
    state: Mapped[str] = mapped_column(Text)
    abandoned: Mapped[bool] = mapped_column(server_default=text("false"))
    revision: Mapped[int] = mapped_column(server_default="1")
    deadline: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    currency: Mapped[str] = mapped_column(Text)
    total_minor: Mapped[int] = mapped_column(BigInteger)
    snapshot: Mapped[dict[str, Any]] = mapped_column(JSONB)


class Hold(Base):
    __tablename__ = "holds"
    __table_args__ = (
        CheckConstraint("state IN ('active', 'consumed', 'released')", name="state"),
    )
    order_id: Mapped[UUID] = mapped_column(ForeignKey("orders.id"), primary_key=True)
    store_id: Mapped[int] = mapped_column(ForeignKey("stores.id"), primary_key=True)
    state: Mapped[str] = mapped_column(Text)


class HoldLine(Base):
    __tablename__ = "hold_lines"
    __table_args__ = (
        ForeignKeyConstraint(
            ["order_id", "store_id"], ["holds.order_id", "holds.store_id"]
        ),
        ForeignKeyConstraint(
            ["store_id", "variant_id", "lot"],
            ["inventory.store_id", "inventory.variant_id", "inventory.lot"],
        ),
        CheckConstraint("quantity > 0", name="quantity"),
    )
    order_id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    store_id: Mapped[int] = mapped_column(primary_key=True)
    variant_id: Mapped[int] = mapped_column(primary_key=True)
    lot: Mapped[str] = mapped_column(
        Text, primary_key=True, server_default=unverified_lot
    )
    quantity: Mapped[int]


class StockMovement(Base):
    __tablename__ = "stock_movements"
    __table_args__ = (
        ForeignKeyConstraint(
            ["store_id", "variant_id", "lot"],
            ["inventory.store_id", "inventory.variant_id", "inventory.lot"],
        ),
        CheckConstraint("physical_delta <> 0 OR held_delta <> 0", name="nonzero_delta"),
    )
    order_id: Mapped[UUID] = mapped_column(ForeignKey("orders.id"), primary_key=True)
    operation: Mapped[str] = mapped_column(Text, primary_key=True)
    store_id: Mapped[int] = mapped_column(primary_key=True)
    variant_id: Mapped[int] = mapped_column(primary_key=True)
    lot: Mapped[str] = mapped_column(
        Text, primary_key=True, server_default=unverified_lot
    )
    physical_delta: Mapped[int]
    held_delta: Mapped[int]


class DeskStockMovement(Base):
    __tablename__ = "desk_stock_movements"
    __table_args__ = (
        ForeignKeyConstraint(
            ["store_id", "variant_id", "lot"],
            ["inventory.store_id", "inventory.variant_id", "inventory.lot"],
        ),
        CheckConstraint("delta <> 0", name="nonzero_delta"),
    )
    store_id: Mapped[int] = mapped_column(primary_key=True)
    variant_id: Mapped[int] = mapped_column(primary_key=True)
    lot: Mapped[str] = mapped_column(Text, primary_key=True)
    revision: Mapped[int] = mapped_column(primary_key=True)
    actor_id: Mapped[UUID] = mapped_column(ForeignKey("users.id"))
    action: Mapped[str] = mapped_column(Text)
    delta: Mapped[int]
    reason: Mapped[str] = mapped_column(Text)
    recorded_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class DeskRoleChange(Base):
    __tablename__ = "desk_role_changes"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id"))
    actor_id: Mapped[UUID] = mapped_column(ForeignKey("users.id"))
    previous_role: Mapped[str] = mapped_column(Text)
    previous_store_id: Mapped[int | None] = mapped_column(ForeignKey("stores.id"))
    role: Mapped[str] = mapped_column(Text)
    store_id: Mapped[int | None] = mapped_column(ForeignKey("stores.id"))
    reason: Mapped[str] = mapped_column(Text)
    recorded_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class Appointment(Base):
    __tablename__ = "appointments"
    __table_args__ = (
        CheckConstraint(
            "state IN ('held', 'booked', 'collected', 'released')", name="state"
        ),
    )
    order_id: Mapped[UUID] = mapped_column(ForeignKey("orders.id"), primary_key=True)
    slot_id: Mapped[int] = mapped_column(ForeignKey("pickup_slots.id"), index=True)
    state: Mapped[str] = mapped_column(Text)


settlement_source_constraint = """
    (source = 'stripe' AND settlement_key NOT LIKE 'cash:%' AND settlement_key NOT LIKE 'bank:%')
    OR (source = 'cash' AND outcome = 'sale' AND settlement_key LIKE 'cash:%')
    OR (source = 'bank' AND settlement_key LIKE 'bank:%')
"""


class CaptureDecision(Base):
    __tablename__ = "capture_decisions"
    __table_args__ = (
        CheckConstraint(
            "outcome IN ('sale', 'reversal') AND amount_minor > 0", name="outcome"
        ),
        CheckConstraint(settlement_source_constraint, name="source"),
    )
    settlement_key: Mapped[str] = mapped_column(Text, primary_key=True)
    intent_id = synonym("settlement_key")
    source: Mapped[str] = mapped_column(Text, server_default="stripe")
    order_id: Mapped[UUID] = mapped_column(ForeignKey("orders.id"), index=True)
    outcome: Mapped[str] = mapped_column(Text)
    amount_minor: Mapped[int] = mapped_column(BigInteger)


class OutboxJob(Base):
    __tablename__ = "outbox_jobs"
    operation_key: Mapped[str] = mapped_column(Text, primary_key=True)
    kind: Mapped[str] = mapped_column(Text)
    order_id: Mapped[UUID | None] = mapped_column(ForeignKey("orders.id"))
    payload: Mapped[dict[str, Any]] = mapped_column(JSONB, server_default=text("'{}'"))
    status: Mapped[str] = mapped_column(Text, server_default="pending")
    lease_generation: Mapped[int] = mapped_column(server_default="0")
    lease_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    next_run_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.clock_timestamp()
    )


class MailProof(Base):
    __tablename__ = "mail_proofs"

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    purpose: Mapped[str] = mapped_column(Text)
    email: Mapped[str] = mapped_column(Text)
    user_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    order_id: Mapped[UUID | None] = mapped_column(ForeignKey("orders.id"))
    # What a stock alert asks for.
    variant_id: Mapped[int | None] = mapped_column(
        ForeignKey("variants.id", ondelete="CASCADE")
    )
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class MailProofToken(Base):
    __tablename__ = "mail_proof_tokens"

    token_hash: Mapped[bytes] = mapped_column(primary_key=True)
    proof_id: Mapped[UUID] = mapped_column(
        ForeignKey("mail_proofs.id", ondelete="CASCADE"), index=True
    )


class StockAlert(Base):
    """One person's open wish for one mail; the row goes when that mail is sent."""

    __tablename__ = "stock_alerts"
    __table_args__ = (
        UniqueConstraint("email", "variant_id"),
        CheckConstraint("locale IN ('vi', 'en')", name="locale"),
    )

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    # Always proven, by an account or by a link: a guest and an account of one address
    # are one person.
    email: Mapped[str] = mapped_column(Text)
    variant_id: Mapped[int] = mapped_column(
        ForeignKey("variants.id", ondelete="CASCADE"), index=True
    )
    # The used proof of the address. A request ends by deleting it, so its links end too,
    # and so does a deletion of the account by a release that does not know this table.
    proof_id: Mapped[UUID] = mapped_column(
        ForeignKey("mail_proofs.id", ondelete="CASCADE"), unique=True
    )
    locale: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    # Its mail is in the outbox.
    queued: Mapped[bool] = mapped_column(server_default=text("false"))
    # The inbox had enough mail until then.
    wait_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class SocialSignupProof(Base):
    __tablename__ = "social_signup_proofs"
    __table_args__ = (
        Index("ix_social_signup_proofs_provider_subject", "provider", "subject"),
    )

    proof_id: Mapped[UUID] = mapped_column(
        ForeignKey("mail_proofs.id", ondelete="CASCADE"), primary_key=True
    )
    provider: Mapped[str] = mapped_column(Text)
    subject: Mapped[str] = mapped_column(Text)
    browser_token_hash: Mapped[bytes]


class StaffInvite(Base):
    """What a `staff_invite` proof grants. The proof holds the address and the end."""

    __tablename__ = "staff_invites"
    __table_args__ = (
        CheckConstraint("role IN ('staff', 'admin')", name="role"),
        CheckConstraint(
            "(role = 'staff') = (store_id IS NOT NULL)", name="staff_store"
        ),
    )

    proof_id: Mapped[UUID] = mapped_column(
        ForeignKey("mail_proofs.id", ondelete="CASCADE"), primary_key=True
    )
    role: Mapped[str] = mapped_column(Text)
    store_id: Mapped[int | None] = mapped_column(ForeignKey("stores.id"))
    reason: Mapped[str] = mapped_column(Text)
    invited_by: Mapped[UUID] = mapped_column(ForeignKey("users.id"), index=True)
    invited_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.clock_timestamp()
    )


class OrderAccessGrant(Base):
    __tablename__ = "order_access_grants"

    token_hash: Mapped[bytes] = mapped_column(primary_key=True)
    order_id: Mapped[UUID] = mapped_column(ForeignKey("orders.id"), index=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class OrderClaim(Base):
    __tablename__ = "order_claims"

    order_id: Mapped[UUID] = mapped_column(ForeignKey("orders.id"), primary_key=True)
    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id"), index=True)
    claimed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.clock_timestamp()
    )


class Shipment(Base):
    __tablename__ = "shipments"
    __table_args__ = (
        UniqueConstraint("order_id", "store_id"),
        CheckConstraint(
            "status IN ('reserved', 'preparing', 'shipped', 'delivered', 'cancelled',"
            " 'returning', 'returned')",
            name="status",
        ),
        CheckConstraint("cash_delivery_attempts BETWEEN 0 AND 2", name="cash_attempts"),
    )
    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    order_id: Mapped[UUID] = mapped_column(ForeignKey("orders.id"))
    store_id: Mapped[int] = mapped_column(ForeignKey("stores.id"))
    status: Mapped[str] = mapped_column(Text)
    cash_delivery_attempts: Mapped[int] = mapped_column(server_default="0")
    promised_on: Mapped[date]
    coverage_revision: Mapped[int]
    fee_vnd: Mapped[int] = mapped_column(BigInteger)
    tracking: Mapped[str | None] = mapped_column(Text)
    shipped_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    delivered_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class DeliveryTrip(Base):
    """One simulated ride of a shipment. Nothing is really on the road."""

    __tablename__ = "delivery_trips"
    __table_args__ = (
        UniqueConstraint("shipment_id", "attempt"),
        CheckConstraint("pace IN ('demo', 'real')", name="pace"),
        CheckConstraint(
            "duration_seconds > 0 AND base_seconds BETWEEN 0 AND duration_seconds "
            "AND speed BETWEEN 1 AND 30",
            name="clock",
        ),
        CheckConstraint(
            "(failed_at IS NULL) = (failed_reason IS NULL)", name="failure"
        ),
    )
    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    shipment_id: Mapped[UUID] = mapped_column(ForeignKey("shipments.id"))
    attempt: Mapped[int]
    # Ward whose centre ends the ride; none when there is no road on file for it.
    place: Mapped[str | None] = mapped_column(Text)
    pace: Mapped[str] = mapped_column(Text)
    duration_seconds: Mapped[int]
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    # Seconds of the ride covered at moved_at. The rest follows from the clock.
    base_seconds: Mapped[float]
    moved_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    speed: Mapped[int] = mapped_column(server_default="1")
    paused: Mapped[bool] = mapped_column(server_default=text("false"))
    on_way_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    near_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    arrived_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    failed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    failed_reason: Mapped[str | None] = mapped_column(Text)
    revision: Mapped[int] = mapped_column(server_default="1")


class Transfer(Base):
    __tablename__ = "transfers"
    __table_args__ = (
        UniqueConstraint("order_id", "source_store_id"),
        CheckConstraint(
            "source_store_id <> destination_store_id", name="distinct_stores"
        ),
        CheckConstraint(
            "status IN ('reserved', 'allocated', 'in_transit', 'arrived', 'cancelled')",
            name="status",
        ),
    )
    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    order_id: Mapped[UUID] = mapped_column(ForeignKey("orders.id"))
    source_store_id: Mapped[int] = mapped_column(ForeignKey("stores.id"))
    destination_store_id: Mapped[int] = mapped_column(ForeignKey("stores.id"))
    status: Mapped[str] = mapped_column(Text)
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    received_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    received_by: Mapped[UUID | None] = mapped_column(ForeignKey("users.id"))


class OrderLine(Base):
    __tablename__ = "order_lines"
    __table_args__ = (
        UniqueConstraint("order_id", "variant_id"),
        CheckConstraint("quantity > 0 AND unit_minor >= 0", name="amounts"),
    )
    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    order_id: Mapped[UUID] = mapped_column(ForeignKey("orders.id"))
    variant_id: Mapped[int] = mapped_column(ForeignKey("variants.id"))
    sku: Mapped[str] = mapped_column(Text)
    name: Mapped[str] = mapped_column(Text)
    size: Mapped[str | None] = mapped_column(Text)
    finish: Mapped[str | None] = mapped_column(Text)
    options: Mapped[dict[str, str]] = mapped_column(JSONB)
    media_id: Mapped[int | None] = mapped_column(ForeignKey("product_media.id"))
    photos: Mapped[list[dict[str, str]]] = mapped_column(
        JSONB, server_default=text("'[]'")
    )
    quantity: Mapped[int]
    unit_minor: Mapped[int] = mapped_column(BigInteger)


class OrderUnit(Base):
    __tablename__ = "order_units"
    __table_args__ = (
        UniqueConstraint("line_id", "ordinal"),
        CheckConstraint(
            "discount_minor >= 0 AND net_minor >= 0 AND discount_minor + net_minor = gross_minor",
            name="net_amount",
        ),
        CheckConstraint("ordinal > 0 AND gross_minor >= 0", name="amounts"),
        CheckConstraint(
            "(shipment_id IS NULL) <> (pickup_store_id IS NULL) AND "
            "(transfer_id IS NULL OR pickup_store_id IS NOT NULL)",
            name="fulfilment_path",
        ),
    )
    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    line_id: Mapped[UUID] = mapped_column(ForeignKey("order_lines.id"))
    ordinal: Mapped[int]
    source_store_id: Mapped[int] = mapped_column(ForeignKey("stores.id"))
    lot: Mapped[str] = mapped_column(Text, server_default=unverified_lot)
    shipment_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("shipments.id"), index=True
    )
    pickup_store_id: Mapped[int | None] = mapped_column(ForeignKey("stores.id"))
    transfer_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("transfers.id"), index=True
    )
    gross_minor: Mapped[int] = mapped_column(BigInteger)
    discount_minor: Mapped[int] = mapped_column(BigInteger)
    net_minor: Mapped[int] = mapped_column(BigInteger)
    disposition: Mapped[str] = mapped_column(Text, server_default="active")


class OrderHistory(Base):
    __tablename__ = "order_history"
    __table_args__ = (UniqueConstraint("order_id", "operation"),)
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    order_id: Mapped[UUID] = mapped_column(ForeignKey("orders.id"))
    operation: Mapped[str] = mapped_column(Text)
    actor_id: Mapped[UUID] = mapped_column(Uuid)
    recorded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    details: Mapped[dict[str, Any] | None] = mapped_column(JSONB)


class DiscountPolicy(Base):
    __tablename__ = "discount_policy"
    __table_args__ = (
        CheckConstraint(
            "id = 1 AND cap_bps BETWEEN 0 AND 10000 AND revision > 0", name="singleton"
        ),
    )
    id: Mapped[int] = mapped_column(primary_key=True)
    cap_bps: Mapped[int]
    revision: Mapped[int] = mapped_column(server_default="1")


class PriceLimits(Base):
    """What price suggestions may do; no row means they are off."""

    __tablename__ = "price_limits"
    __table_args__ = (
        CheckConstraint(
            "id = 1 AND max_percent BETWEEN 1 AND 90 AND lowest_vnd > 0 "
            "AND revision > 0",
            name="singleton",
        ),
    )
    id: Mapped[int] = mapped_column(primary_key=True)
    max_percent: Mapped[int]
    lowest_vnd: Mapped[int] = mapped_column(BigInteger)
    # Slugs of the goods that never get a suggestion.
    left_out: Mapped[list[str]] = mapped_column(JSONB)
    revision: Mapped[int]


class PriceDecision(Base):
    __tablename__ = "price_decisions"
    __table_args__ = (
        CheckConstraint("action IN ('accept', 'dismiss')", name="action"),
    )
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    product_id: Mapped[int] = mapped_column(ForeignKey("products.id"), index=True)
    action: Mapped[str] = mapped_column(Text)
    # For each SKU the regular price, the one it had and the suggested one, in dong.
    prices: Mapped[dict[str, dict[str, int]]] = mapped_column(JSONB)
    decided_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.clock_timestamp()
    )


class DiscountCode(Base):
    __tablename__ = "discount_codes"
    __table_args__ = (
        CheckConstraint(
            "(kind = 'percent' AND value BETWEEN 1 AND 10000) OR "
            "(kind = 'fixed' AND value > 0)",
            name="value",
        ),
        CheckConstraint("ends_at IS NULL OR starts_at < ends_at", name="window"),
    )
    code: Mapped[str] = mapped_column(Text, primary_key=True)
    kind: Mapped[str] = mapped_column(Text)
    value: Mapped[int] = mapped_column(BigInteger)
    stackable: Mapped[bool]
    active: Mapped[bool]
    starts_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    ends_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    revision: Mapped[int] = mapped_column(server_default="1")


payment_method_constraint = """
    (method = 'card' AND expected_minor > 0 AND state <> 'cash_due'
        AND (currency = 'VND' OR state NOT IN ('deposit_paid', 'cash_received', 'void')))
    OR (method = 'no_charge' AND state = 'no_charge')
    OR (method IN ('cash_pickup', 'cash_delivery') AND currency = 'VND'
        AND expected_minor > 0 AND state IN ('cash_due', 'cash_received', 'void')
        AND provider_session_id IS NULL AND provider_intent_id IS NULL)
    OR (method = 'bank_transfer' AND currency = 'VND'
        AND expected_minor > 0 AND state IN ('pending', 'captured', 'closed', 'reversal_due')
        AND provider_session_id IS NULL AND provider_intent_id IS NULL)
"""


class Payment(Base):
    __tablename__ = "payments"
    __table_args__ = (
        CheckConstraint("expected_minor >= 0", name="nonnegative_amount"),
        CheckConstraint(
            "(expected_minor = 0) = (state = 'no_charge')", name="no_charge_amount"
        ),
        CheckConstraint(payment_method_constraint, name="method"),
        Index(
            "ix_payments_cash_due",
            "order_id",
            postgresql_where=text("state IN ('cash_due', 'deposit_paid')"),
        ),
    )
    order_id: Mapped[UUID] = mapped_column(ForeignKey("orders.id"), primary_key=True)
    currency: Mapped[str] = mapped_column(Text)
    expected_minor: Mapped[int] = mapped_column(BigInteger)
    state: Mapped[str] = mapped_column(Text)
    method: Mapped[str] = mapped_column(Text, server_default="card")

    provider_session_id: Mapped[str | None] = mapped_column(Text, unique=True)
    provider_intent_id: Mapped[str | None] = mapped_column(Text, unique=True)
    first_sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_checked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    refund_generation: Mapped[int] = mapped_column(server_default="0")
    refund_lease_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    review_reason: Mapped[str | None] = mapped_column(Text)


class BankTransfer(Base):
    """Money that came in, as the payment service reported it. Never deleted."""

    __tablename__ = "bank_transfers"
    __table_args__ = (
        CheckConstraint("amount_minor > 0", name="positive_amount"),
        CheckConstraint(
            """
            (order_id IS NOT NULL AND content IS NULL
                AND outcome IN ('paid', 'wrong_amount', 'late', 'second', 'not_kept'))
            OR (order_id IS NULL AND content IS NOT NULL AND outcome = 'unmatched')
            OR (order_id IS NULL AND content IS NULL
                AND outcome IN ('returned', 'not_an_order'))
            """,
            name="outcome",
        ),
    )
    # "webhook:" or "api:" and the id that SePay uses there.
    id: Mapped[str] = mapped_column(Text, primary_key=True)
    other_report_id: Mapped[str | None] = mapped_column(Text, unique=True)
    reference: Mapped[str] = mapped_column(Text, index=True)
    amount_minor: Mapped[int] = mapped_column(BigInteger)
    transferred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    received_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.clock_timestamp()
    )
    order_id: Mapped[UUID | None] = mapped_column(ForeignKey("orders.id"), index=True)
    # The payer's words, only while staff must find out what the money is for.
    content: Mapped[str | None] = mapped_column(Text)
    outcome: Mapped[str] = mapped_column(Text)


class EventInbox(Base):
    __tablename__ = "event_inbox"
    __table_args__ = (Index("ix_event_inbox_ready", "status", "next_run_at"),)
    event_id: Mapped[str] = mapped_column(Text, primary_key=True)
    object_id: Mapped[str] = mapped_column(Text)
    kind: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(Text, server_default="pending")
    lease_generation: Mapped[int] = mapped_column(server_default="0")
    lease_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    next_run_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.clock_timestamp()
    )
    received_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.clock_timestamp()
    )


class Refund(Base):
    __tablename__ = "refunds"
    __table_args__ = (
        CheckConstraint("amount_minor > 0", name="positive_amount"),
        Index(
            "uq_refunds_delivery_fee",
            "settlement_key",
            unique=True,
            postgresql_where=text("includes_delivery_fee"),
        ),
    )
    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    order_id: Mapped[UUID] = mapped_column(ForeignKey("orders.id"), index=True)
    booking_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("bookings.id"), index=True
    )
    settlement_key: Mapped[str] = mapped_column(
        ForeignKey("capture_decisions.settlement_key"), index=True
    )
    intent_id = synonym("settlement_key")
    operation: Mapped[str] = mapped_column(Text, unique=True)
    amount_minor: Mapped[int] = mapped_column(BigInteger)
    includes_delivery_fee: Mapped[bool] = mapped_column(server_default=text("false"))
    status: Mapped[str] = mapped_column(Text, server_default="due")
    review_reason: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.clock_timestamp()
    )
    next_attempt_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.clock_timestamp()
    )


class RefundUnit(Base):
    __tablename__ = "refund_units"
    unit_id: Mapped[UUID] = mapped_column(
        ForeignKey("order_units.id"), primary_key=True
    )
    # One item can go back in two parts: the deposit on the card, the rest in cash.
    refund_id: Mapped[UUID] = mapped_column(
        ForeignKey("refunds.id"), primary_key=True, index=True
    )
    # The part of the item in this refund; null is the whole item.
    amount_minor: Mapped[int | None] = mapped_column(BigInteger)


class RefundAttempt(Base):
    __tablename__ = "refund_attempts"
    __table_args__ = (UniqueConstraint("refund_id", "generation"),)
    key: Mapped[str] = mapped_column(Text, primary_key=True)
    refund_id: Mapped[UUID] = mapped_column(ForeignKey("refunds.id"))
    generation: Mapped[int]
    first_sent_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    succeeded_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    provider_refund_id: Mapped[str | None] = mapped_column(Text, unique=True)
    status: Mapped[str] = mapped_column(Text)


class ReturnClaim(Base):
    __tablename__ = "return_claims"
    __table_args__ = (
        Index(
            "uq_return_claims_active_unit",
            "unit_id",
            unique=True,
            postgresql_where=text(
                "status IN ('requested', 'approved', 'received', 'completed')"
            ),
        ),
        CheckConstraint(
            "(exchange_lot IS NULL OR (exchange_variant_id IS NOT NULL "
            "AND status IN ('approved', 'received'))) "
            "AND (exchange_expires_at IS NULL OR exchange_lot IS NOT NULL)",
            name="exchange_hold",
        ),
    )
    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    unit_id: Mapped[UUID] = mapped_column(ForeignKey("order_units.id"))
    order_id: Mapped[UUID] = mapped_column(ForeignKey("orders.id"), index=True)
    status: Mapped[str] = mapped_column(Text)
    reason: Mapped[str] = mapped_column(Text)
    issue: Mapped[str | None] = mapped_column(Text)
    requested_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    cutoff_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    condition: Mapped[str | None] = mapped_column(Text)
    verified_issue: Mapped[str | None] = mapped_column(Text)
    inspection_reason: Mapped[str | None] = mapped_column(Text)
    exchange_variant_id: Mapped[int | None] = mapped_column(ForeignKey("variants.id"))
    # Set while one item of this lot is held at the store that takes the old one back.
    exchange_lot: Mapped[str | None] = mapped_column(Text)
    exchange_expires_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True)
    )


class ReturnPhoto(Base):
    __tablename__ = "return_photos"
    __table_args__ = (
        CheckConstraint(
            "(claim_id IS NULL AND trade_in_id IS NULL AND warranty_id IS NULL "
            "AND review_id IS NULL AND thread_id IS NULL) OR content IS NOT NULL",
            name="sent",
        ),
        CheckConstraint(
            "(claim_id IS NULL OR order_id IS NOT NULL) AND "
            "(order_id IS NULL OR trade_in_id IS NULL) AND "
            "(warranty_id IS NULL OR (order_id IS NOT NULL AND claim_id IS NULL)) AND "
            "(review_id IS NULL OR "
            "(order_id IS NULL AND trade_in_id IS NULL AND thread_id IS NULL)) AND "
            "(thread_id IS NULL OR (order_id IS NULL AND trade_in_id IS NULL)) AND "
            "(thread_id IS NULL) = (message_seq IS NULL)",
            name="subject",
        ),
        ForeignKeyConstraint(
            ["thread_id", "message_seq"],
            ["support_messages.thread_id", "support_messages.seq"],
            ondelete="CASCADE",
        ),
        Index("ix_return_photos_thread_id", "thread_id", "message_seq"),
        Index("ix_return_photos_owner_id", "owner_id", "created_at"),
    )
    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    # Null for a photo of a bike offered in trade.
    order_id: Mapped[UUID | None] = mapped_column(ForeignKey("orders.id"), index=True)
    # Null until a return request uses the photo.
    claim_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("return_claims.id"), index=True
    )
    trade_in_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("trade_ins.id", ondelete="CASCADE"), index=True
    )
    warranty_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("warranty_requests.id"), index=True
    )
    # A photo of a review or of a chat message; the table holds every private photo.
    review_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("reviews.id", ondelete="CASCADE"), index=True
    )
    thread_id: Mapped[UUID | None]
    message_seq: Mapped[int | None]
    owner_id: Mapped[UUID] = mapped_column(Uuid)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    # In the database, not in the folder of public product photos.
    content: Mapped[bytes | None] = mapped_column(LargeBinary, deferred=True)


class TradeIn(Base):
    __tablename__ = "trade_ins"
    __table_args__ = (
        UniqueConstraint("user_id", "request_key"),
        CheckConstraint("status IN ('requested', 'quoted', 'declined')", name="status"),
        CheckConstraint(
            "(status = 'quoted') = (credit_vnd IS NOT NULL) AND "
            "(credit_vnd IS NULL OR credit_vnd BETWEEN 1 AND 99999999)",
            name="credit",
        ),
        CheckConstraint("status <> 'declined' OR note IS NOT NULL", name="refusal"),
        CheckConstraint("order_id IS NULL OR status = 'quoted'", name="spent"),
        CheckConstraint(
            "(proposed_vnd IS NULL) = (proposed_by IS NULL) AND "
            "(proposed_vnd IS NULL OR proposed_vnd BETWEEN 1 AND 99999999)",
            name="proposal",
        ),
        Index(
            "uq_trade_ins_order_id",
            "order_id",
            unique=True,
            postgresql_where=text("order_id IS NOT NULL"),
        ),
    )
    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id"), index=True)
    # Where the customer brings the old bike.
    store_id: Mapped[int] = mapped_column(ForeignKey("stores.id"))
    request_key: Mapped[str] = mapped_column(Text)
    bike: Mapped[str] = mapped_column(Text)
    condition: Mapped[str] = mapped_column(Text)
    # Null without consent. An empty list means there are no findings to show.
    photo_findings: Mapped[list[str] | None] = mapped_column(ARRAY(Text))
    status: Mapped[str] = mapped_column(Text)
    credit_vnd: Mapped[int | None] = mapped_column(BigInteger)
    note: Mapped[str | None] = mapped_column(Text)
    # The order that holds the credit; cleared again if that order never goes through.
    order_id: Mapped[UUID | None] = mapped_column(ForeignKey("orders.id"))
    # The last moment a quote can go into a new order; see trade_in_credit.quote_ends.
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # A large quote that waits for an administrator. After a refusal only the note
    # stays, with the administrator's reason for the staff.
    proposed_vnd: Mapped[int | None] = mapped_column(BigInteger)
    proposed_note: Mapped[str | None] = mapped_column(Text)
    proposed_by: Mapped[UUID | None] = mapped_column(ForeignKey("users.id"))
    requested_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    revision: Mapped[int] = mapped_column(server_default="1")


class PreOwnedBike(Base):
    __tablename__ = "pre_owned_bikes"
    __table_args__ = (
        UniqueConstraint("inspected_by", "request_key"),
        CheckConstraint(
            "condition_grade IN ('like_new', 'good', 'fair')", name="grade"
        ),
        CheckConstraint("btrim(condition_vi) <> ''", name="condition_vi"),
        CheckConstraint("btrim(condition_en) <> ''", name="condition_en"),
        CheckConstraint(
            "jsonb_typeof(inspection_checks) = 'object'", name="inspection_checks"
        ),
        CheckConstraint("warranty_months BETWEEN 0 AND 36", name="warranty_months"),
        CheckConstraint("revision > 0", name="revision"),
        Index(
            "uq_pre_owned_bikes_trade_in_id",
            "trade_in_id",
            unique=True,
            postgresql_where=text("trade_in_id IS NOT NULL"),
        ),
    )

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    product_id: Mapped[int] = mapped_column(ForeignKey("products.id"), unique=True)
    variant_id: Mapped[int] = mapped_column(ForeignKey("variants.id"), unique=True)
    trade_in_id: Mapped[UUID | None] = mapped_column(ForeignKey("trade_ins.id"))
    store_id: Mapped[int] = mapped_column(ForeignKey("stores.id"), index=True)
    unit_code: Mapped[str] = mapped_column(Text, unique=True)
    condition_grade: Mapped[str] = mapped_column(Text)
    condition_vi: Mapped[str] = mapped_column(Text)
    condition_en: Mapped[str] = mapped_column(Text)
    inspection_checks: Mapped[dict[str, str]] = mapped_column(JSONB)
    frame_serial: Mapped[str | None] = mapped_column(Text)
    warranty_months: Mapped[int] = mapped_column(server_default="6")
    inspected_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    inspected_by: Mapped[UUID] = mapped_column(ForeignKey("users.id"))
    request_key: Mapped[str | None] = mapped_column(Text)
    request_digest: Mapped[str | None] = mapped_column(Text)
    revision: Mapped[int] = mapped_column(server_default="1")


class OrderAction(Base):
    __tablename__ = "order_actions"
    order_id: Mapped[UUID] = mapped_column(ForeignKey("orders.id"), primary_key=True)
    key: Mapped[str] = mapped_column(Text, primary_key=True)
    digest: Mapped[str] = mapped_column(Text)
    response: Mapped[dict[str, Any]] = mapped_column(JSONB)


class ShippingWeightBand(Base):
    __tablename__ = "shipping_weight_bands"
    __table_args__ = (
        CheckConstraint(
            "max_weight_grams > 0 AND fee_vnd >= 0 AND revision > 0", name="terms"
        ),
    )
    locality: Mapped[str] = mapped_column(
        ForeignKey("delivery_localities.code"), primary_key=True
    )
    max_weight_grams: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    fee_vnd: Mapped[int] = mapped_column(BigInteger)
    revision: Mapped[int] = mapped_column(server_default="1")
    active: Mapped[bool] = mapped_column(server_default=text("true"))


class HardwareFitEvidence(Base):
    __tablename__ = "hardware_fit_evidence"
    __table_args__ = (
        CheckConstraint(
            "(host_lot IS NULL AND attachment_lot IS NULL) OR "
            "(host_lot IS NOT NULL AND attachment_lot IS NOT NULL AND "
            "btrim(host_lot) NOT IN ('', 'unverified') AND "
            "btrim(attachment_lot) NOT IN ('', 'unverified'))",
            name="lots",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    host_variant_id: Mapped[int] = mapped_column(ForeignKey("variants.id"), index=True)
    attachment_variant_id: Mapped[int] = mapped_column(ForeignKey("variants.id"))
    host_revision: Mapped[int]
    attachment_revision: Mapped[int]
    host_lot: Mapped[str | None] = mapped_column(Text)
    attachment_lot: Mapped[str | None] = mapped_column(Text)
    interface: Mapped[str] = mapped_column(Text)
    evidence: Mapped[dict[str, JsonValue]] = mapped_column(JSONB)
    withdrawn_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Service(Base):
    __tablename__ = "services"

    code: Mapped[str] = mapped_column(Text, primary_key=True)
    name_en: Mapped[str] = mapped_column(Text)
    name_vi: Mapped[str] = mapped_column(Text)
    minutes: Mapped[int]
    price_vnd: Mapped[int] = mapped_column(BigInteger)
    assessment: Mapped[bool]
    active: Mapped[bool] = mapped_column(server_default=text("true"))
    revision: Mapped[int] = mapped_column(server_default="1")


class WorkshopDay(Base):
    __tablename__ = "workshop_days"

    store_id: Mapped[int] = mapped_column(ForeignKey("stores.id"), primary_key=True)
    day: Mapped[date] = mapped_column(primary_key=True)
    intervals: Mapped[list[list[int]]] = mapped_column(JSONB)
    revision: Mapped[int] = mapped_column(server_default="1")


class CartService(Base):
    __tablename__ = "cart_services"

    id: Mapped[UUID] = mapped_column(primary_key=True)
    checkout_id: Mapped[UUID] = mapped_column(
        ForeignKey("carts.checkout_id"), index=True
    )
    service_code: Mapped[str] = mapped_column(ForeignKey("services.code"))
    store_id: Mapped[int] = mapped_column(ForeignKey("stores.id"))
    starts_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    goods_skus: Mapped[list[str]] = mapped_column(JSONB, server_default=text("'[]'"))
    fit_pin: Mapped[str | None] = mapped_column(Text)


class Booking(Base):
    __tablename__ = "bookings"
    __table_args__ = (
        ForeignKeyConstraint(
            ["store_id", "day"], ["workshop_days.store_id", "workshop_days.day"]
        ),
        Index(None, "store_id", "day"),
        CheckConstraint("starts_at < ends_at", name="interval"),
        CheckConstraint(
            "gross_minor >= discount_minor AND discount_minor >= 0 AND net_minor = gross_minor - discount_minor",
            name="price",
        ),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True)
    order_id: Mapped[UUID | None] = mapped_column(ForeignKey("orders.id"), index=True)
    cart_service_id: Mapped[UUID | None]
    service_code: Mapped[str] = mapped_column(ForeignKey("services.code"))
    service_revision: Mapped[int]
    name: Mapped[str] = mapped_column(Text)
    store_id: Mapped[int]
    day: Mapped[date]
    starts_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    ends_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    state: Mapped[str] = mapped_column(Text)
    revision: Mapped[int] = mapped_column(server_default="1")
    gross_minor: Mapped[int] = mapped_column(BigInteger)
    discount_minor: Mapped[int] = mapped_column(BigInteger)
    net_minor: Mapped[int] = mapped_column(BigInteger)
    fit_pin: Mapped[str | None] = mapped_column(Text)
    policy: Mapped[dict[str, Any]] = mapped_column(JSONB)
    checked_in_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    reason: Mapped[str | None] = mapped_column(Text)


class Assessment(Base):
    __tablename__ = "assessments"
    __table_args__ = (UniqueConstraint("principal", "request_key"),)

    booking_id: Mapped[UUID] = mapped_column(
        ForeignKey("bookings.id"), primary_key=True
    )
    principal: Mapped[UUID]
    request_key: Mapped[str] = mapped_column(Text)
    request_data: Mapped[dict[str, Any]] = mapped_column(JSONB)
    response_data: Mapped[dict[str, Any]] = mapped_column(JSONB)
    events: Mapped[list[dict[str, Any]]] = mapped_column(
        JSONB, server_default=text("'[]'")
    )


class RepairQuote(Base):
    __tablename__ = "repair_quotes"

    assessment_id: Mapped[UUID] = mapped_column(
        ForeignKey("assessments.booking_id"), primary_key=True
    )
    version: Mapped[int] = mapped_column(primary_key=True)
    author_id: Mapped[UUID] = mapped_column(ForeignKey("users.id"))
    issued_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    reason: Mapped[str] = mapped_column(Text)
    starts_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    decision: Mapped[str | None] = mapped_column(Text)
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    decided_by: Mapped[UUID | None]
    work_booking_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("bookings.id"), unique=True
    )
    # Finished before Tori recorded repair payments: nobody knows if it was paid.
    payment_untracked: Mapped[bool] = mapped_column(server_default=text("false"))


class RepairLine(Base):
    __tablename__ = "repair_lines"
    __table_args__ = (
        ForeignKeyConstraint(
            ["assessment_id", "version"],
            ["repair_quotes.assessment_id", "repair_quotes.version"],
        ),
    )

    assessment_id: Mapped[UUID] = mapped_column(primary_key=True)
    version: Mapped[int] = mapped_column(primary_key=True)
    ordinal: Mapped[int] = mapped_column(primary_key=True)
    scope: Mapped[dict[str, Any]] = mapped_column(JSONB)


class RepairPayment(Base):
    """The orders that paid for a finished repair, at most one of them still in force."""

    __tablename__ = "repair_payments"
    __table_args__ = (
        Index(
            "uq_repair_payments_current",
            "assessment_id",
            unique=True,
            postgresql_where=text("NOT replaced"),
        ),
    )

    order_id: Mapped[UUID] = mapped_column(ForeignKey("orders.id"), primary_key=True)
    assessment_id: Mapped[UUID] = mapped_column(
        ForeignKey("assessments.booking_id"), index=True
    )
    # Fully refunded, and paid again by a later order.
    replaced: Mapped[bool] = mapped_column(server_default=text("false"))


class RepairStockMovement(Base):
    __tablename__ = "repair_stock_movements"
    __table_args__ = (
        ForeignKeyConstraint(
            ["assessment_id", "version"],
            ["repair_quotes.assessment_id", "repair_quotes.version"],
        ),
        ForeignKeyConstraint(
            ["store_id", "variant_id", "lot"],
            ["inventory.store_id", "inventory.variant_id", "inventory.lot"],
        ),
        CheckConstraint("physical_delta <> 0 OR held_delta <> 0", name="nonzero_delta"),
    )

    assessment_id: Mapped[UUID] = mapped_column(primary_key=True)
    version: Mapped[int] = mapped_column(primary_key=True)
    operation: Mapped[str] = mapped_column(Text, primary_key=True)
    store_id: Mapped[int] = mapped_column(primary_key=True)
    variant_id: Mapped[int] = mapped_column(primary_key=True)
    lot: Mapped[str] = mapped_column(Text, primary_key=True)
    physical_delta: Mapped[int]
    held_delta: Mapped[int]
    actor_id: Mapped[UUID]
    recorded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class BookingUnit(Base):
    __tablename__ = "booking_units"

    booking_id: Mapped[UUID] = mapped_column(
        ForeignKey("bookings.id"), primary_key=True
    )
    unit_id: Mapped[UUID] = mapped_column(
        ForeignKey("order_units.id"), primary_key=True, index=True
    )
    fitted: Mapped[bool] = mapped_column(server_default=text("false"))


class FitNotice(Base):
    __tablename__ = "fit_notices"

    booking_id: Mapped[UUID] = mapped_column(
        ForeignKey("bookings.id"), primary_key=True
    )
    evidence_id: Mapped[int] = mapped_column(ForeignKey("hardware_fit_evidence.id"))
    withdrawn_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    withdrawn_by: Mapped[UUID | None] = mapped_column(Uuid)
    reason: Mapped[str] = mapped_column(Text)
    resolution: Mapped[dict[str, Any] | None] = mapped_column(JSONB(none_as_null=True))
    staff_attestation: Mapped[dict[str, Any] | None] = mapped_column(
        JSONB(none_as_null=True)
    )


class CartProposal(Base):
    __tablename__ = "cart_proposals"

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    checkout_id: Mapped[UUID] = mapped_column(
        ForeignKey("carts.checkout_id", ondelete="CASCADE")
    )
    principal: Mapped[UUID] = mapped_column(Uuid)
    session_hash: Mapped[bytes]
    cart_revision: Mapped[int]
    variant_id: Mapped[int]
    sku: Mapped[str] = mapped_column(Text)
    options: Mapped[dict[str, str]] = mapped_column(JSONB)
    variant_revision: Mapped[int]
    unit_vnd: Mapped[int] = mapped_column(BigInteger)
    quantity: Mapped[int]
    previous_quantity: Mapped[int]
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    consumed: Mapped[bool] = mapped_column(server_default=text("false"))


class SupportThread(Base):
    __tablename__ = "support_threads"
    __table_args__ = (
        CheckConstraint("(customer_id IS NULL) <> (order_id IS NULL)", name="owner"),
        UniqueConstraint("customer_id", "first_id"),
        UniqueConstraint("order_id", "first_id"),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    customer_id: Mapped[UUID | None] = mapped_column(ForeignKey("users.id"))
    order_id: Mapped[UUID | None] = mapped_column(ForeignKey("orders.id"))
    first_id: Mapped[UUID]
    claimant_id: Mapped[UUID | None] = mapped_column(ForeignKey("users.id"))
    closed: Mapped[bool] = mapped_column(server_default=text("false"))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.clock_timestamp()
    )


class SupportMessage(Base):
    __tablename__ = "support_messages"
    __table_args__ = (UniqueConstraint("thread_id", "sender_id", "client_id"),)

    thread_id: Mapped[UUID] = mapped_column(
        ForeignKey("support_threads.id"), primary_key=True
    )
    seq: Mapped[int] = mapped_column(primary_key=True)
    sender_id: Mapped[UUID]
    staff: Mapped[bool]
    client_id: Mapped[UUID]
    body: Mapped[str] = mapped_column(Text)
    sent_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.clock_timestamp()
    )


class AssistantSetting(Base):
    __tablename__ = "assistant_settings"
    __table_args__ = (
        CheckConstraint("id = 1", name="singleton"),
        CheckConstraint(
            "daily_nanodollars >= 0 AND monthly_nanodollars >= 0", name="caps"
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=False)
    enabled: Mapped[bool] = mapped_column(server_default=text("true"))
    # NULL means that an admin chose no cap.
    daily_nanodollars: Mapped[int | None] = mapped_column(
        BigInteger, server_default="2000000000"
    )
    monthly_nanodollars: Mapped[int | None] = mapped_column(
        BigInteger, server_default="20000000000"
    )


class AssistantDailySpend(Base):
    __tablename__ = "assistant_daily_spend"
    __table_args__ = (CheckConstraint("nanodollars >= 0", name="nonnegative"),)

    day: Mapped[date] = mapped_column(primary_key=True)
    nanodollars: Mapped[int] = mapped_column(BigInteger, server_default="0")


class AssistantAddressKey(Base):
    """The secret of one day that hides the network addresses in that day's turns."""

    __tablename__ = "assistant_address_keys"

    day: Mapped[date] = mapped_column(primary_key=True)
    key: Mapped[bytes]


class AssistantDailyTurn(Base):
    __tablename__ = "assistant_daily_turns"
    __table_args__ = (CheckConstraint("turns > 0", name="positive"),)

    day: Mapped[date] = mapped_column(primary_key=True)
    # An account, a guest session, or the keyed hash of a network address.
    principal: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    turns: Mapped[int]
    # Booked by a network address; stays 0 for an account or a guest session.
    nanodollars: Mapped[int] = mapped_column(BigInteger, server_default="0")


class AssistantTurn(Base):
    """What a turn did and cost. It never holds the text or who asked."""

    __tablename__ = "assistant_turns"
    __table_args__ = (
        CheckConstraint(
            "mode IN ('model', 'handover', 'fallback', 'stopped')", name="mode"
        ),
    )

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.clock_timestamp(), index=True
    )
    mode: Mapped[str] = mapped_column(Text)
    reason: Mapped[str | None] = mapped_column(Text)
    tools: Mapped[list[str]] = mapped_column(JSONB)
    stops: Mapped[list[str]] = mapped_column(JSONB)
    milliseconds: Mapped[int]
    nanodollars: Mapped[int] = mapped_column(BigInteger)
    helpful: Mapped[bool | None]
    # The kind of each sentence that was replaced because no record backed it.
    corrections: Mapped[list[str]] = mapped_column(JSONB, server_default="[]")
    # A hash of this id and the asking session: it checks a rating, and names nobody.
    owner_proof: Mapped[bytes | None]


class AssistantExchange(Base):
    __tablename__ = "assistant_exchanges"
    __table_args__ = (
        CheckConstraint(
            "(session_hash IS NULL) <> (guest_id IS NULL)", name="one_session"
        ),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    session_hash: Mapped[bytes | None] = mapped_column(
        ForeignKey("sessions.token_hash", ondelete="CASCADE"), index=True
    )
    guest_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("guest_sessions.id", ondelete="CASCADE"), index=True
    )
    # Leads a rating back to the words that it is about.
    turn_id: Mapped[UUID | None] = mapped_column(Uuid)
    question: Mapped[str] = mapped_column(Text)
    answer: Mapped[str] = mapped_column(Text)
    product_ids: Mapped[list[str]] = mapped_column(JSONB)


class KnowledgeAnswer(Base):
    """What staff have written about one topic. The assistant reads it to answer."""

    __tablename__ = "knowledge_answers"
    __table_args__ = (
        CheckConstraint(
            "char_length(title_vi) BETWEEN 1 AND 200 AND char_length(title_en) <= 200",
            name="title",
        ),
        CheckConstraint(
            "char_length(body_vi) BETWEEN 1 AND 2000 AND char_length(body_en) <= 2000",
            name="body",
        ),
        CheckConstraint("revision > 0", name="revision"),
    )

    key: Mapped[str] = mapped_column(Text, primary_key=True)
    title_vi: Mapped[str] = mapped_column(Text)
    body_vi: Mapped[str] = mapped_column(Text)
    # Empty until somebody translates it: the assistant can tell it in English anyway.
    title_en: Mapped[str] = mapped_column(Text, server_default="")
    body_en: Mapped[str] = mapped_column(Text, server_default="")
    published: Mapped[bool] = mapped_column(server_default=text("false"))
    revision: Mapped[int] = mapped_column(server_default="1")


class KnowledgeText(Base):
    """A question of customers, or a sentence, that leads to what it is about."""

    __tablename__ = "knowledge_texts"
    __table_args__ = (
        UniqueConstraint("source", "text"),
        Index(
            None,
            "text",
            postgresql_using="gist",
            postgresql_ops={"text": "gist_trgm_ops"},
        ),
        Index(
            None,
            "plain",
            postgresql_using="gist",
            postgresql_ops={"plain": "gist_trgm_ops"},
        ),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    source: Mapped[str] = mapped_column(Text)  # "answer:delivery", "journal:chon-co-xe"
    text: Mapped[str] = mapped_column(Text)
    # Without capitals and accents, for people who type without them.
    plain: Mapped[str] = mapped_column(
        Text,
        Computed(
            f"translate(lower(normalize(text)), '{_accents}', '{_unaccented}')",
            persisted=True,
        ),
    )
    # Written by a person. The sentences are cut from their source again when it changes.
    question: Mapped[bool]
    # shortcut: compared one by one, 3 ms for 6,000 texts. Add an HNSW index past 100,000.
    embedding: Mapped[Vector | None] = mapped_column(Embedding())


class KnowledgeGap(Base):
    """A question without a good answer. It goes with its turn after 90 days."""

    __tablename__ = "knowledge_gaps"
    __table_args__ = (
        CheckConstraint(
            "reason IN ('unknown', 'handover', 'fallback', 'unhelpful')", name="reason"
        ),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    turn_id: Mapped[UUID] = mapped_column(
        ForeignKey("assistant_turns.id", ondelete="CASCADE"), unique=True
    )
    # Whose it is, so that it goes with their account or with "New chat".
    user_id: Mapped[UUID | None] = mapped_column(ForeignKey("users.id"), index=True)
    guest_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("guest_sessions.id", ondelete="SET NULL"), index=True
    )
    # As the model got them: private details were removed before.
    question: Mapped[str] = mapped_column(Text)
    before: Mapped[str | None] = mapped_column(Text)
    answer: Mapped[str] = mapped_column(Text)
    reason: Mapped[str] = mapped_column(Text)
    resolved: Mapped[bool] = mapped_column(server_default=text("false"))


class SupportHours(Base):
    __tablename__ = "support_hours"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=False)
    revision: Mapped[int]
    schedule: Mapped[dict[str, JsonValue]] = mapped_column(JSONB)


class Review(Base):
    __tablename__ = "reviews"
    __table_args__ = (
        UniqueConstraint("line_id", "author_id"),
        CheckConstraint("rating BETWEEN 1 AND 5", name="rating"),
        CheckConstraint("char_length(body) BETWEEN 1 AND 2000", name="body"),
        CheckConstraint(
            "char_length(display_name) BETWEEN 1 AND 40", name="display_name"
        ),
        CheckConstraint("sample_shown IS NULL OR hidden", name="sample_hidden"),
        CheckConstraint("deleted_at IS NULL OR hidden", name="deleted"),
    )
    line_id: Mapped[UUID] = mapped_column(ForeignKey("order_lines.id"))
    author_id: Mapped[UUID] = mapped_column(ForeignKey("users.id"))
    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    hidden: Mapped[bool] = mapped_column(server_default=text("false"))
    # NULL for what a buyer wrote. A sample of the demo seed is always `hidden`, so a
    # release that can't label it never shows it; this says whether it is on show here.
    sample_shown: Mapped[bool | None]
    # Only what the author typed for the public; never taken from the account.
    display_name: Mapped[str | None] = mapped_column(Text)
    # Taken back by the author after moderation: the row keeps its change log.
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    rating: Mapped[int]
    body: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )

    @hybrid_property
    def sample(self) -> bool:
        return self.sample_shown is not None

    @sample.inplace.expression
    @classmethod
    def _sample(cls) -> ColumnElement[bool]:
        return cls.sample_shown.is_not(None)

    @hybrid_property
    def shown(self) -> bool:
        return not self.hidden if self.sample_shown is None else self.sample_shown

    @shown.inplace.expression
    @classmethod
    def _shown(cls) -> ColumnElement[bool]:
        return func.coalesce(cls.sample_shown, ~cls.hidden)


class ReviewChange(Base):
    __tablename__ = "review_changes"
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    review_id: Mapped[UUID] = mapped_column(ForeignKey("reviews.id"))
    actor_id: Mapped[UUID] = mapped_column(ForeignKey("users.id"))
    hidden: Mapped[bool]
    reason: Mapped[str] = mapped_column(Text)
    # Older reasons were written for staff alone, so their authors never get them.
    for_author: Mapped[bool] = mapped_column(server_default=text("false"))
    recorded_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class FrameSerial(Base):
    """One row per entry. A correction adds a row; only `holds` ever changes,
    and account deletion clears `reason`."""

    __tablename__ = "frame_serials"
    __table_args__ = (
        Index(
            "uq_frame_serials_unit",
            "unit_id",
            unique=True,
            postgresql_where=text("holds"),
        ),
        Index(
            "uq_frame_serials_brand_serial",
            func.lower(text("brand")),
            "serial",
            unique=True,
            postgresql_where=text("holds"),
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    unit_id: Mapped[UUID] = mapped_column(ForeignKey("order_units.id"), index=True)
    brand: Mapped[str] = mapped_column(Text)
    serial: Mapped[str] = mapped_column(Text)
    reason: Mapped[str | None] = mapped_column(Text)
    actor_id: Mapped[UUID] = mapped_column(ForeignKey("users.id"))
    store_id: Mapped[int] = mapped_column(ForeignKey("stores.id"))
    recorded_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.clock_timestamp()
    )
    # False once the entry is corrected, or once the bike is sold again.
    holds: Mapped[bool] = mapped_column(server_default=text("true"))


class WarrantyRequest(Base):
    __tablename__ = "warranty_requests"
    __table_args__ = (
        CheckConstraint(
            "status IN ('requested', 'accepted', 'refused', 'sent_to_brand',"
            " 'repaired', 'closed')",
            name="status",
        ),
        CheckConstraint("status <> 'refused' OR note IS NOT NULL", name="refusal"),
        Index(
            "uq_warranty_requests_open_unit",
            "unit_id",
            unique=True,
            postgresql_where=text("status NOT IN ('refused', 'closed')"),
        ),
    )

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    order_id: Mapped[UUID] = mapped_column(ForeignKey("orders.id"), index=True)
    unit_id: Mapped[UUID] = mapped_column(ForeignKey("order_units.id"), index=True)
    status: Mapped[str] = mapped_column(Text)
    fault: Mapped[str] = mapped_column(Text)
    # The latest message from the store; order_history keeps the earlier ones.
    note: Mapped[str | None] = mapped_column(Text)
    requested_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class LaunchItem(Base):
    """Something the shop might stock, when enough buyers vote for it."""

    __tablename__ = "launch_items"
    __table_args__ = (
        CheckConstraint("(opened_at IS NULL) = (closes_at IS NULL)", name="opening"),
        CheckConstraint("outcome IN ('stocked', 'declined')", name="outcome"),
        CheckConstraint("outcome IS NULL OR closes_at IS NOT NULL", name="closing"),
        CheckConstraint(
            "(reason_vi IS NOT NULL) = (outcome IS NOT DISTINCT FROM 'declined')"
            " AND (reason_en IS NOT NULL) = (reason_vi IS NOT NULL)",
            name="reason",
        ),
    )
    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    name_vi: Mapped[str] = mapped_column(Text)
    name_en: Mapped[str] = mapped_column(Text)
    intro_vi: Mapped[str] = mapped_column(Text)
    intro_en: Mapped[str] = mapped_column(Text)
    photo_id: Mapped[UUID | None] = mapped_column(Uuid, unique=True)
    opened_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    closes_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    outcome: Mapped[str | None] = mapped_column(Text)
    reason_vi: Mapped[str | None] = mapped_column(Text)
    reason_en: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class LaunchVote(Base):
    __tablename__ = "launch_votes"
    item_id: Mapped[UUID] = mapped_column(
        ForeignKey("launch_items.id"), primary_key=True
    )
    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id"), primary_key=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class LaunchBuild(Base):
    """A saved setup that its owner wants to show. Not approved yet while NULL."""

    __tablename__ = "launch_builds"
    __table_args__ = (
        CheckConstraint(
            "(reason IS NOT NULL) = (approved IS NOT DISTINCT FROM false)",
            name="reason",
        ),
        CheckConstraint(
            "(approved IS NULL) = (reviewed_by IS NULL)"
            " AND (approved IS NULL) = (reviewed_at IS NULL)",
            name="reviewed",
        ),
    )
    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    setup_id: Mapped[UUID] = mapped_column(
        ForeignKey("setups.id", ondelete="CASCADE"), unique=True
    )
    author_id: Mapped[UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    name: Mapped[str] = mapped_column(Text)
    body: Mapped[str] = mapped_column(Text)
    author: Mapped[str | None] = mapped_column(Text)
    approved: Mapped[bool | None]
    reason: Mapped[str | None] = mapped_column(Text)
    reviewed_by: Mapped[UUID | None] = mapped_column(ForeignKey("users.id"))
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class GroupRide(Base):
    """Cancelled once it has a reason; a ride is never deleted."""

    __tablename__ = "group_rides"
    __table_args__ = (
        CheckConstraint("level IN ('easy', 'medium', 'hard')", name="level"),
        CheckConstraint("minutes > 0 AND km > 0 AND places > 0", name="positive"),
    )
    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    store_id: Mapped[int] = mapped_column(ForeignKey("stores.id"))
    name_vi: Mapped[str] = mapped_column(Text)
    name_en: Mapped[str] = mapped_column(Text)
    about_vi: Mapped[str] = mapped_column(Text)
    about_en: Mapped[str] = mapped_column(Text)
    starts_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    minutes: Mapped[int]
    km: Mapped[int]
    level: Mapped[str] = mapped_column(Text)
    places: Mapped[int]
    revision: Mapped[int] = mapped_column(server_default="1")
    cancel_reason: Mapped[str | None] = mapped_column(Text)


class RideSignup(Base):
    __tablename__ = "ride_signups"

    ride_id: Mapped[UUID] = mapped_column(
        ForeignKey("group_rides.id", ondelete="CASCADE"), primary_key=True
    )
    user_id: Mapped[UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), primary_key=True, index=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class DiscussionPost(Base):
    """A question about a product, or a comment under an article or a build."""

    __tablename__ = "discussion_posts"
    __table_args__ = (
        CheckConstraint(
            "num_nonnulls(product_id, journal_slug, build_id) = 1", name="place"
        ),
        CheckConstraint("char_length(body) BETWEEN 1 AND 1000", name="body"),
        CheckConstraint(
            "(answer IS NULL) = (answered_by IS NULL)"
            " AND (answer IS NULL) = (answered_at IS NULL)"
            " AND (answer IS NULL OR product_id IS NOT NULL)",
            name="answer",
        ),
        CheckConstraint(
            "(moderation_reason IS NULL) = (moderated_by IS NULL)"
            " AND (moderation_reason IS NULL) = (moderated_at IS NULL)"
            " AND (NOT hidden OR moderation_reason IS NOT NULL)",
            name="moderated",
        ),
    )
    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    author_id: Mapped[UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    product_id: Mapped[int | None] = mapped_column(
        ForeignKey("products.id", ondelete="CASCADE"), index=True
    )
    journal_slug: Mapped[str | None] = mapped_column(
        ForeignKey("journal_posts.slug", ondelete="CASCADE"), index=True
    )
    build_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("launch_builds.id", ondelete="CASCADE"), index=True
    )
    # Only what the author typed for the public; never taken from the account.
    author: Mapped[str | None] = mapped_column(Text)
    body: Mapped[str] = mapped_column(Text)
    answer: Mapped[str | None] = mapped_column(Text)
    answered_by: Mapped[UUID | None] = mapped_column(ForeignKey("users.id"))
    answered_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    hidden: Mapped[bool] = mapped_column(server_default=text("false"))
    # Why staff last hid or restored it; the author reads it while hidden.
    moderation_reason: Mapped[str | None] = mapped_column(Text)
    moderated_by: Mapped[UUID | None] = mapped_column(ForeignKey("users.id"))
    moderated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.clock_timestamp()
    )


class ContentReport(Base):
    """Someone says that a post, a review or a build is bad. Open until decided."""

    __tablename__ = "content_reports"
    __table_args__ = (
        CheckConstraint("num_nonnulls(post_id, review_id, build_id) = 1", name="what"),
        CheckConstraint(
            "reason IN ('spam', 'abuse', 'personal', 'misleading', 'other')",
            name="reason",
        ),
        CheckConstraint("char_length(note) BETWEEN 1 AND 500", name="note"),
        CheckConstraint(
            "(decided_at IS NULL) = (decided_by IS NULL)"
            " AND (decided_at IS NULL) = (decision_reason IS NULL)",
            name="decided",
        ),
        UniqueConstraint("reporter_id", "post_id"),
        UniqueConstraint("reporter_id", "review_id"),
        UniqueConstraint("reporter_id", "build_id"),
    )
    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    reporter_id: Mapped[UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE")
    )
    post_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("discussion_posts.id", ondelete="CASCADE"), index=True
    )
    review_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("reviews.id", ondelete="CASCADE"), index=True
    )
    build_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("launch_builds.id", ondelete="CASCADE"), index=True
    )
    reason: Mapped[str] = mapped_column(Text)
    note: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.clock_timestamp()
    )
    decided_by: Mapped[UUID | None] = mapped_column(ForeignKey("users.id"))
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    decision_reason: Mapped[str | None] = mapped_column(Text)


class HandoverEvent(Base):
    __tablename__ = "handover_events"

    id: Mapped[int] = mapped_column(primary_key=True)
    bike_unit_id: Mapped[UUID] = mapped_column(ForeignKey("order_units.id"), index=True)
    unit_id: Mapped[UUID] = mapped_column(ForeignKey("order_units.id"))
    actor_id: Mapped[UUID] = mapped_column(ForeignKey("users.id"))
    store_id: Mapped[int] = mapped_column(ForeignKey("stores.id"))
    recorded_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.clock_timestamp()
    )
    facts: Mapped[dict[str, Any]] = mapped_column(JSONB)


class PartHotspot(Base):
    __tablename__ = "part_hotspots"

    id: Mapped[int] = mapped_column(primary_key=True)
    variant_id: Mapped[int] = mapped_column(ForeignKey("variants.id"), index=True)
    revision: Mapped[int]
    media_id: Mapped[int] = mapped_column(ForeignKey("product_media.id"))
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    details: Mapped[dict[str, Any]] = mapped_column(JSONB)


class Favourite(Base):
    __tablename__ = "favourites"

    user_id: Mapped[UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    product_id: Mapped[int] = mapped_column(
        ForeignKey("products.id", ondelete="CASCADE"), primary_key=True, index=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class Notice(Base):
    """One line behind the bell; the page makes its words from kind and reference."""

    __tablename__ = "notices"

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    # No foreign key, see `notices.note`; a deletion of the account deletes the rows.
    user_id: Mapped[UUID] = mapped_column(Uuid, index=True)
    kind: Mapped[str] = mapped_column(Text)
    reference: Mapped[UUID | None] = mapped_column(Uuid)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.clock_timestamp()
    )
    read_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class PushSubscription(Base):
    """A Web Push endpoint a customer opted into; cleaned up on sign-out and deletion."""

    __tablename__ = "push_subscriptions"

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    user_id: Mapped[UUID] = mapped_column(Uuid, index=True)
    session_id: Mapped[UUID] = mapped_column(
        ForeignKey("sessions.id", ondelete="CASCADE"), index=True
    )
    endpoint: Mapped[str] = mapped_column(Text, unique=True)
    p256dh: Mapped[str] = mapped_column(Text)
    auth: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
