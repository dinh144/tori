"""Let a customer have the assistant remember their height and budget."""

import sqlalchemy as sa
from alembic import op

revision = "f_assistant_preferences"
down_revision = "f_search_misses"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "assistant_preferences",
        sa.Column(
            "user_id",
            sa.Uuid(),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column("height_cm", sa.Integer()),
        sa.Column("budget_vnd", sa.Integer()),
        sa.CheckConstraint("height_cm BETWEEN 100 AND 250", name="height"),
        sa.CheckConstraint("budget_vnd BETWEEN 100000 AND 1000000000", name="budget"),
    )


def downgrade() -> None:
    op.execute("""
        DO $$ BEGIN
            LOCK TABLE assistant_preferences IN ACCESS EXCLUSIVE MODE;
            IF EXISTS (SELECT 1 FROM assistant_preferences) THEN
                RAISE EXCEPTION 'Cannot discard what customers let the assistant remember';
            END IF;
        END $$
    """)
    op.drop_table("assistant_preferences")
