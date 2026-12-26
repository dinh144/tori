"""Items that buyers vote for, and one vote per buyer and item."""

import sqlalchemy as sa
from alembic import op

revision = "f_launch"
down_revision = "f_email_stops"
branch_labels = None
depends_on = None


def upgrade() -> None:
    created = sa.Column(
        "created_at",
        sa.DateTime(timezone=True),
        server_default=sa.func.now(),
        nullable=False,
    )
    op.create_table(
        "launch_items",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("name_vi", sa.Text(), nullable=False),
        sa.Column("name_en", sa.Text(), nullable=False),
        sa.Column("intro_vi", sa.Text(), nullable=False),
        sa.Column("intro_en", sa.Text(), nullable=False),
        sa.Column("photo_id", sa.Uuid(), unique=True),
        sa.Column("opened_at", sa.DateTime(timezone=True)),
        sa.Column("closes_at", sa.DateTime(timezone=True)),
        sa.Column("outcome", sa.Text()),
        sa.Column("reason_vi", sa.Text()),
        sa.Column("reason_en", sa.Text()),
        created.copy(),
        sa.CheckConstraint("(opened_at IS NULL) = (closes_at IS NULL)", name="opening"),
        sa.CheckConstraint("outcome IN ('stocked', 'declined')", name="outcome"),
        sa.CheckConstraint("outcome IS NULL OR closes_at IS NOT NULL", name="closing"),
        sa.CheckConstraint(
            "(reason_vi IS NOT NULL) = (outcome IS NOT DISTINCT FROM 'declined')"
            " AND (reason_en IS NOT NULL) = (reason_vi IS NOT NULL)",
            name="reason",
        ),
    )
    op.create_table(
        "launch_votes",
        sa.Column(
            "item_id", sa.Uuid(), sa.ForeignKey("launch_items.id"), primary_key=True
        ),
        sa.Column("user_id", sa.Uuid(), sa.ForeignKey("users.id"), primary_key=True),
        created.copy(),
    )


def downgrade() -> None:
    op.execute("""
        DO $$ BEGIN
            LOCK TABLE launch_items, launch_votes IN ACCESS EXCLUSIVE MODE;
            IF EXISTS (SELECT 1 FROM launch_items) THEN
                RAISE EXCEPTION 'Cannot discard launch items and votes';
            END IF;
        END $$
    """)
    op.drop_table("launch_votes")
    op.drop_table("launch_items")
