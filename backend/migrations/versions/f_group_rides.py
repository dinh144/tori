"""The shop creates group rides, and customers sign up for them."""

import sqlalchemy as sa
from alembic import op

revision = "f_group_rides"
down_revision = "f_discussion"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "group_rides",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("store_id", sa.Integer(), sa.ForeignKey("stores.id"), nullable=False),
        sa.Column("name_vi", sa.Text(), nullable=False),
        sa.Column("name_en", sa.Text(), nullable=False),
        sa.Column("about_vi", sa.Text(), nullable=False),
        sa.Column("about_en", sa.Text(), nullable=False),
        sa.Column("starts_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("minutes", sa.Integer(), nullable=False),
        sa.Column("km", sa.Integer(), nullable=False),
        sa.Column("level", sa.Text(), nullable=False),
        sa.Column("places", sa.Integer(), nullable=False),
        sa.Column("revision", sa.Integer(), server_default="1", nullable=False),
        sa.Column("cancel_reason", sa.Text()),
        sa.CheckConstraint("level IN ('easy', 'medium', 'hard')", name="level"),
        sa.CheckConstraint("minutes > 0 AND km > 0 AND places > 0", name="positive"),
    )
    op.create_table(
        "ride_signups",
        sa.Column(
            "ride_id",
            sa.Uuid(),
            sa.ForeignKey("group_rides.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column(
            "user_id",
            sa.Uuid(),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            primary_key=True,
            index=True,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
    )


def downgrade() -> None:
    op.execute("""
        DO $$ BEGIN
            LOCK TABLE group_rides, ride_signups IN ACCESS EXCLUSIVE MODE;
            IF EXISTS (SELECT 1 FROM group_rides) THEN
                RAISE EXCEPTION 'Cannot discard the group rides and who signed up';
            END IF;
        END $$
    """)
    op.drop_table("ride_signups")
    op.drop_table("group_rides")
