"""Saved customer delivery addresses with at most one default per account."""

import sqlalchemy as sa
from alembic import op

revision = "f_customer_addresses"
down_revision = "f_warranty_photos"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "customer_addresses",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "user_id",
            sa.Uuid(),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("label", sa.Text()),
        sa.Column("recipient_name", sa.Text(), nullable=False),
        sa.Column("phone", sa.Text(), nullable=False),
        sa.Column("locality", sa.Text(), nullable=False),
        sa.Column("ward", sa.Text()),
        sa.Column("street", sa.Text(), nullable=False),
        sa.Column(
            "is_default",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("false"),
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.CheckConstraint(
            "length(btrim(recipient_name)) > 0 "
            "AND length(btrim(phone)) > 0 "
            "AND length(btrim(locality)) > 0 "
            "AND length(btrim(street)) > 0",
            name="non_empty",
        ),
    )
    op.create_index(
        op.f("ix_customer_addresses_user_id"),
        "customer_addresses",
        ["user_id"],
        unique=False,
    )
    op.create_index(
        "uq_customer_addresses_default",
        "customer_addresses",
        ["user_id"],
        unique=True,
        postgresql_where=sa.text("is_default"),
    )


def downgrade() -> None:
    op.drop_index("uq_customer_addresses_default", table_name="customer_addresses")
    op.drop_index(
        op.f("ix_customer_addresses_user_id"), table_name="customer_addresses"
    )
    op.drop_table("customer_addresses")
