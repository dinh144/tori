"""Optional name and phone saved to a customer account."""

import sqlalchemy as sa
from alembic import op

revision = "f_customer_profile"
down_revision = "f_trade_in_photo_review"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("users", sa.Column("name", sa.Text(), nullable=True))
    op.add_column("users", sa.Column("phone", sa.Text(), nullable=True))


def downgrade() -> None:
    op.drop_column("users", "phone")
    op.drop_column("users", "name")
