"""Let a customer switch off their own block on the home page."""

import sqlalchemy as sa
from alembic import op

revision = "f_personal_home"
down_revision = "f_price_suggestions"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # The default keeps the previous release working: it does not name the column.
    op.add_column(
        "users",
        sa.Column(
            "personal_home", sa.Boolean(), nullable=False, server_default=sa.true()
        ),
    )


def downgrade() -> None:
    op.drop_column("users", "personal_home")
