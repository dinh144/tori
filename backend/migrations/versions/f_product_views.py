"""Page views per product and day, for the popular sort. Nothing about the visitor."""

import sqlalchemy as sa
from alembic import op

revision = "f_product_views"
down_revision = "f_warranty_photos"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "product_views",
        sa.Column("day", sa.Date(), primary_key=True),
        sa.Column(
            "product_id",
            sa.Integer(),
            sa.ForeignKey("products.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column(
            "demo", sa.Boolean(), primary_key=True, server_default=sa.text("false")
        ),
        sa.Column("views", sa.Integer(), nullable=False),
        sa.CheckConstraint("views > 0", name="views"),
    )


def downgrade() -> None:
    op.drop_table("product_views")
