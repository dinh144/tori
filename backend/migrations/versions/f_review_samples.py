"""Sample reviews, chosen names and reviews taken back by their author."""

import sqlalchemy as sa
from alembic import op

revision = "f_review_samples"
down_revision = "f_assistant_limits"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # All nullable, because the release before this one keeps writing reviews.
    op.add_column("reviews", sa.Column("sample_shown", sa.Boolean()))
    op.add_column("reviews", sa.Column("display_name", sa.Text()))
    op.add_column("reviews", sa.Column("deleted_at", sa.DateTime(timezone=True)))
    op.create_check_constraint(
        "display_name", "reviews", "char_length(display_name) BETWEEN 1 AND 40"
    )
    # That release shows whatever is not hidden, and has no label for a sample.
    op.create_check_constraint(
        "sample_hidden", "reviews", "sample_shown IS NULL OR hidden"
    )
    op.create_check_constraint("deleted", "reviews", "deleted_at IS NULL OR hidden")


def downgrade() -> None:
    op.execute("""
        DO $$ BEGIN
            LOCK TABLE reviews IN ACCESS EXCLUSIVE MODE;
            IF EXISTS (
                SELECT 1 FROM reviews
                WHERE sample_shown IS NOT NULL
                    OR display_name IS NOT NULL OR deleted_at IS NOT NULL
            ) THEN
                RAISE EXCEPTION 'Cannot tell sample reviews from real ones without '
                    'the sample_shown column, or keep names and deletions';
            END IF;
        END $$
    """)
    op.drop_constraint("deleted", "reviews", type_="check")
    op.drop_constraint("sample_hidden", "reviews", type_="check")
    op.drop_constraint("display_name", "reviews", type_="check")
    op.drop_column("reviews", "deleted_at")
    op.drop_column("reviews", "display_name")
    op.drop_column("reviews", "sample_shown")
