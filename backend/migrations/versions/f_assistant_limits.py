"""Count questions and spending per address a day, and cap spending by default."""

import sqlalchemy as sa
from alembic import op

revision = "f_assistant_limits"
down_revision = "f_deletion_notes"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "assistant_address_keys",
        sa.Column("day", sa.Date(), primary_key=True),
        sa.Column("key", sa.LargeBinary(), nullable=False),
    )
    op.add_column(
        "assistant_daily_turns",
        sa.Column("nanodollars", sa.BigInteger(), server_default="0", nullable=False),
    )
    # NULL still means no cap, but only once an admin chooses it.
    op.alter_column(
        "assistant_settings", "daily_nanodollars", server_default="2000000000"
    )
    op.alter_column(
        "assistant_settings", "monthly_nanodollars", server_default="20000000000"
    )
    op.execute(
        "UPDATE assistant_settings SET"
        " daily_nanodollars = COALESCE(daily_nanodollars, 2000000000),"
        " monthly_nanodollars = COALESCE(monthly_nanodollars, 20000000000)"
    )


def downgrade() -> None:
    # The caps keep their values: the older release reads them too.
    op.alter_column("assistant_settings", "monthly_nanodollars", server_default=None)
    op.alter_column("assistant_settings", "daily_nanodollars", server_default=None)
    op.drop_column("assistant_daily_turns", "nanodollars")
    op.drop_table("assistant_address_keys")
