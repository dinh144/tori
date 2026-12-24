"""Test rides, the free first-year service and trade-in credit."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "f_after_sale"
down_revision = "f_session_proof"
branch_labels = None
depends_on = None

codes = ("test-ride", "first-year-service")


def upgrade() -> None:
    services = sa.table(
        "services",
        sa.column("code", sa.Text()),
        sa.column("name_en", sa.Text()),
        sa.column("name_vi", sa.Text()),
        sa.column("minutes", sa.Integer()),
        sa.column("price_vnd", sa.BigInteger()),
        sa.column("assessment", sa.Boolean()),
    )
    op.bulk_insert(
        services,
        [
            {
                "code": "test-ride",
                "name_en": "Test Ride",
                "name_vi": "Đạp thử xe",
                "minutes": 30,
                "price_vnd": 0,
                "assessment": True,
            },
            {
                "code": "first-year-service",
                "name_en": "First-Year Service",
                "name_vi": "Bảo dưỡng năm đầu",
                "minutes": 30,
                "price_vnd": 0,
                "assessment": True,
            },
        ],
    )
    op.create_table(
        "trade_ins",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("user_id", sa.Uuid(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("store_id", sa.Integer(), sa.ForeignKey("stores.id"), nullable=False),
        sa.Column("request_key", sa.Text(), nullable=False),
        sa.Column("bike", sa.Text(), nullable=False),
        sa.Column("condition", sa.Text(), nullable=False),
        sa.Column("status", sa.Text(), nullable=False),
        sa.Column("credit_vnd", sa.BigInteger()),
        sa.Column("note", sa.Text()),
        sa.Column("order_id", sa.Uuid(), sa.ForeignKey("orders.id")),
        sa.Column("requested_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("revision", sa.Integer(), nullable=False, server_default="1"),
        sa.UniqueConstraint("user_id", "request_key"),
        sa.CheckConstraint(
            "status IN ('requested', 'quoted', 'declined')", name="status"
        ),
        sa.CheckConstraint(
            "(status = 'quoted') = (credit_vnd IS NOT NULL) AND "
            "(credit_vnd IS NULL OR credit_vnd BETWEEN 1 AND 99999999)",
            name="credit",
        ),
        sa.CheckConstraint("status <> 'declined' OR note IS NOT NULL", name="refusal"),
        sa.CheckConstraint("order_id IS NULL OR status = 'quoted'", name="spent"),
    )
    op.create_index("ix_trade_ins_user_id", "trade_ins", ["user_id"])
    # One credit per order, and an order holds one credit at most.
    op.create_index(
        "uq_trade_ins_order_id",
        "trade_ins",
        ["order_id"],
        unique=True,
        postgresql_where=sa.text("order_id IS NOT NULL"),
    )
    op.alter_column("return_photos", "order_id", nullable=True)
    op.add_column(
        "return_photos",
        sa.Column("trade_in_id", sa.Uuid(), sa.ForeignKey("trade_ins.id")),
    )
    op.create_index("ix_return_photos_trade_in_id", "return_photos", ["trade_in_id"])
    op.drop_constraint(op.f("ck_return_photos_sent"), "return_photos", type_="check")
    op.create_check_constraint(
        "sent",
        "return_photos",
        "(claim_id IS NULL AND trade_in_id IS NULL) OR content IS NOT NULL",
    )
    op.create_check_constraint(
        "subject",
        "return_photos",
        "(claim_id IS NULL OR order_id IS NOT NULL) AND "
        "(order_id IS NULL OR trade_in_id IS NULL)",
    )
    # What an amount was before and after a trade-in decision.
    op.add_column("admin_audit_events", sa.Column("details", postgresql.JSONB()))


def downgrade() -> None:
    op.execute("""
        DO $$ BEGIN
            IF EXISTS (SELECT 1 FROM trade_ins)
                OR EXISTS (SELECT 1 FROM return_photos WHERE order_id IS NULL)
                OR EXISTS (SELECT 1 FROM bookings
                           WHERE service_code IN ('test-ride', 'first-year-service'))
            THEN
                RAISE EXCEPTION 'Refusing to discard test rides, services or trade-ins';
            END IF;
        END $$
    """)
    op.drop_column("admin_audit_events", "details")
    op.drop_constraint(op.f("ck_return_photos_subject"), "return_photos", type_="check")
    op.drop_constraint(op.f("ck_return_photos_sent"), "return_photos", type_="check")
    op.create_check_constraint(
        "sent", "return_photos", "claim_id IS NULL OR content IS NOT NULL"
    )
    op.drop_index("ix_return_photos_trade_in_id", "return_photos")
    op.drop_column("return_photos", "trade_in_id")
    op.alter_column("return_photos", "order_id", nullable=False)
    op.drop_table("trade_ins")
    op.execute(
        sa.text("DELETE FROM services WHERE code IN :codes").bindparams(
            sa.bindparam("codes", expanding=True, value=list(codes))
        )
    )
