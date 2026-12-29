"""Inspected pre-owned bikes for resale, each with a unique code and condition."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "f_pre_owned_bikes"
down_revision = "f_box_assembly"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "pre_owned_bikes",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "product_id",
            sa.Integer(),
            sa.ForeignKey("products.id"),
            nullable=False,
            unique=True,
        ),
        sa.Column(
            "variant_id",
            sa.Integer(),
            sa.ForeignKey("variants.id"),
            nullable=False,
            unique=True,
        ),
        sa.Column(
            "trade_in_id",
            sa.Uuid(),
            sa.ForeignKey("trade_ins.id"),
            nullable=True,
        ),
        sa.Column(
            "store_id",
            sa.Integer(),
            sa.ForeignKey("stores.id"),
            nullable=False,
            index=True,
        ),
        sa.Column("unit_code", sa.Text(), nullable=False, unique=True),
        sa.Column("condition_grade", sa.Text(), nullable=False),
        sa.Column("condition_vi", sa.Text(), nullable=False),
        sa.Column("condition_en", sa.Text(), nullable=False),
        sa.Column(
            "inspection_checks",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
        ),
        sa.Column("frame_serial", sa.Text(), nullable=True),
        sa.Column("warranty_months", sa.Integer(), server_default="6", nullable=False),
        sa.Column("inspected_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "inspected_by",
            sa.Uuid(),
            sa.ForeignKey("users.id"),
            nullable=False,
        ),
        sa.Column("revision", sa.Integer(), server_default="1", nullable=False),
        sa.Column("request_key", sa.Text(), nullable=True),
        sa.Column("request_digest", sa.Text(), nullable=True),
        sa.UniqueConstraint("inspected_by", "request_key"),
        sa.CheckConstraint(
            "condition_grade IN ('like_new', 'good', 'fair')", name="grade"
        ),
        sa.CheckConstraint("btrim(condition_vi) <> ''", name="condition_vi"),
        sa.CheckConstraint("btrim(condition_en) <> ''", name="condition_en"),
        sa.CheckConstraint(
            "jsonb_typeof(inspection_checks) = 'object'", name="inspection_checks"
        ),
        sa.CheckConstraint("warranty_months BETWEEN 0 AND 36", name="warranty_months"),
        sa.CheckConstraint("revision > 0", name="revision"),
    )
    op.create_index(
        "uq_pre_owned_bikes_trade_in_id",
        "pre_owned_bikes",
        ["trade_in_id"],
        unique=True,
        postgresql_where=sa.text("trade_in_id IS NOT NULL"),
    )


def downgrade() -> None:
    op.execute("LOCK TABLE pre_owned_bikes IN ACCESS EXCLUSIVE MODE")
    op.execute("""
        DO $$ BEGIN
            IF EXISTS (SELECT 1 FROM pre_owned_bikes) THEN
                RAISE EXCEPTION 'Cannot downgrade with pre-owned bikes: stock and order history depend on their inspection records';
            END IF;
        END $$;
    """)
    op.drop_index("uq_pre_owned_bikes_trade_in_id", table_name="pre_owned_bikes")
    op.drop_table("pre_owned_bikes")
