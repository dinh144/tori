"""Customers show a bike that they put together, after staff have read it."""

import sqlalchemy as sa
from alembic import op

revision = "f_builds"
down_revision = "f_full_shop_indexes"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "launch_builds",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "setup_id",
            sa.Uuid(),
            sa.ForeignKey("setups.id", ondelete="CASCADE"),
            nullable=False,
            unique=True,
        ),
        sa.Column(
            "author_id",
            sa.Uuid(),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
            index=True,
        ),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column("author", sa.Text()),
        sa.Column("approved", sa.Boolean()),
        sa.Column("reason", sa.Text()),
        sa.Column("reviewed_by", sa.Uuid(), sa.ForeignKey("users.id")),
        sa.Column("reviewed_at", sa.DateTime(timezone=True)),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.CheckConstraint(
            "(reason IS NOT NULL) = (approved IS NOT DISTINCT FROM false)",
            name="reason",
        ),
        sa.CheckConstraint(
            "(approved IS NULL) = (reviewed_by IS NULL)"
            " AND (approved IS NULL) = (reviewed_at IS NULL)",
            name="reviewed",
        ),
    )


def downgrade() -> None:
    op.execute("""
        DO $$ BEGIN
            LOCK TABLE launch_builds IN ACCESS EXCLUSIVE MODE;
            IF EXISTS (SELECT 1 FROM launch_builds) THEN
                RAISE EXCEPTION 'Cannot discard the builds of customers';
            END IF;
        END $$
    """)
    op.drop_table("launch_builds")
