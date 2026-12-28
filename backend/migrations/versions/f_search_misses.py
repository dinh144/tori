"""Words that customers searched and found nothing for. Nothing about the searcher."""

import sqlalchemy as sa
from alembic import op

revision = "f_search_misses"
down_revision = "f_review_chat_photos"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "search_misses",
        sa.Column("day", sa.Date(), primary_key=True),
        sa.Column("words", sa.Text(), primary_key=True),
        sa.Column("spelling", sa.Text(), nullable=False),
        sa.Column("times", sa.Integer(), nullable=False),
        sa.CheckConstraint("times > 0", name="times"),
    )


def downgrade() -> None:
    op.drop_table("search_misses")
