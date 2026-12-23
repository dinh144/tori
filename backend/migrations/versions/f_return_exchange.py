"""Let a return request ask for another size or colour of the same product."""

import sqlalchemy as sa
from alembic import op

revision = "f_return_exchange"
down_revision = "f_return_photos"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "return_claims",
        sa.Column("exchange_variant_id", sa.Integer(), sa.ForeignKey("variants.id")),
    )
    op.add_column("return_claims", sa.Column("exchange_lot", sa.Text()))
    op.add_column(
        "return_claims", sa.Column("exchange_expires_at", sa.DateTime(timezone=True))
    )
    op.create_check_constraint(
        op.f("ck_return_claims_exchange_hold"),
        "return_claims",
        "(exchange_lot IS NULL OR (exchange_variant_id IS NOT NULL "
        "AND status IN ('approved', 'received'))) "
        "AND (exchange_expires_at IS NULL OR exchange_lot IS NOT NULL)",
    )


def downgrade() -> None:
    op.execute("""
        DO $$ BEGIN
            LOCK TABLE return_claims IN ACCESS EXCLUSIVE MODE;
            IF EXISTS (
                SELECT 1 FROM return_claims WHERE exchange_variant_id IS NOT NULL
            ) THEN
                RAISE EXCEPTION 'Refusing to discard exchanges';
            END IF;
        END $$
    """)
    op.drop_constraint(op.f("ck_return_claims_exchange_hold"), "return_claims")
    op.drop_column("return_claims", "exchange_expires_at")
    op.drop_column("return_claims", "exchange_lot")
    op.drop_column("return_claims", "exchange_variant_id")
