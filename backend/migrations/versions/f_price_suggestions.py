"""Limits an administrator sets for price suggestions, and each decision on one."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "f_price_suggestions"
down_revision = "f_point_offers"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "price_limits",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("max_percent", sa.Integer(), nullable=False),
        sa.Column("lowest_vnd", sa.BigInteger(), nullable=False),
        sa.Column("left_out", postgresql.JSONB(), nullable=False),
        sa.Column("revision", sa.Integer(), nullable=False),
        sa.CheckConstraint(
            "id = 1 AND max_percent BETWEEN 1 AND 90 AND lowest_vnd > 0 "
            "AND revision > 0",
            name="singleton",
        ),
    )
    op.create_table(
        "price_decisions",
        sa.Column("id", sa.BigInteger(), primary_key=True),
        sa.Column(
            "product_id", sa.Integer(), sa.ForeignKey("products.id"), nullable=False
        ),
        sa.Column("action", sa.Text(), nullable=False),
        sa.Column("prices", postgresql.JSONB(), nullable=False),
        sa.Column(
            "decided_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.clock_timestamp(),
            nullable=False,
        ),
        sa.CheckConstraint("action IN ('accept', 'dismiss')", name="action"),
    )
    op.create_index("ix_price_decisions_product_id", "price_decisions", ["product_id"])


def downgrade() -> None:
    op.execute("""
        DO $$ BEGIN
            IF EXISTS (SELECT 1 FROM price_decisions) THEN
                RAISE EXCEPTION 'Refusing to discard price decisions';
            END IF;
        END $$
    """)
    op.drop_table("price_decisions")
    op.drop_table("price_limits")
