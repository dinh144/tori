"""Store address and map link."""

import sqlalchemy as sa
from alembic import op

revision = "f_store_info"
down_revision = "f_support"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("stores", sa.Column("address", sa.Text()))
    op.add_column("stores", sa.Column("map_url", sa.Text()))


def downgrade() -> None:
    op.drop_column("stores", "map_url")
    op.drop_column("stores", "address")
