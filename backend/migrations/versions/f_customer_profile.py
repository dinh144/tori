"""Let a customer keep a name and a phone number on the account."""

import sqlalchemy as sa
from alembic import op

revision = "f_customer_profile"
down_revision = "f_repair_payments"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("users", sa.Column("display_name", sa.Text()))
    op.add_column("users", sa.Column("phone", sa.Text()))


def downgrade() -> None:
    op.drop_column("users", "phone")
    op.drop_column("users", "display_name")
