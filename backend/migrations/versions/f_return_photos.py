"""Keep the photos a customer adds to a request about faulty goods."""

import sqlalchemy as sa
from alembic import op

revision = "f_return_photos"
down_revision = "f_rewards"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "return_photos",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("order_id", sa.Uuid(), sa.ForeignKey("orders.id"), nullable=False),
        sa.Column("claim_id", sa.Uuid(), sa.ForeignKey("return_claims.id")),
        sa.Column("owner_id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("content", sa.LargeBinary()),
        sa.CheckConstraint("claim_id IS NULL OR content IS NOT NULL", name="sent"),
    )
    op.create_index("ix_return_photos_order_id", "return_photos", ["order_id"])
    op.create_index("ix_return_photos_claim_id", "return_photos", ["claim_id"])
    op.create_index(
        "ix_return_photos_owner_id", "return_photos", ["owner_id", "created_at"]
    )


def downgrade() -> None:
    op.execute("""
        DO $$ BEGIN
            LOCK TABLE return_photos IN ACCESS EXCLUSIVE MODE;
            IF EXISTS (SELECT 1 FROM return_photos WHERE claim_id IS NOT NULL) THEN
                RAISE EXCEPTION 'Refusing to discard photos of return requests';
            END IF;
        END $$
    """)
    op.drop_table("return_photos")
