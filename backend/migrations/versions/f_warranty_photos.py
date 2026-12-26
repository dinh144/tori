"""Let a warranty request keep photos, in the table that holds those of returns."""

import sqlalchemy as sa
from alembic import op

revision = "f_warranty_photos"
down_revision = "f_change_log"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "return_photos",
        sa.Column("warranty_id", sa.Uuid(), sa.ForeignKey("warranty_requests.id")),
    )
    op.create_index("ix_return_photos_warranty_id", "return_photos", ["warranty_id"])
    op.drop_constraint(op.f("ck_return_photos_sent"), "return_photos", type_="check")
    op.drop_constraint(op.f("ck_return_photos_subject"), "return_photos", type_="check")
    op.create_check_constraint(
        "sent",
        "return_photos",
        "(claim_id IS NULL AND trade_in_id IS NULL AND warranty_id IS NULL) OR "
        "content IS NOT NULL",
    )
    op.create_check_constraint(
        "subject",
        "return_photos",
        "(claim_id IS NULL OR order_id IS NOT NULL) AND "
        "(order_id IS NULL OR trade_in_id IS NULL) AND "
        "(warranty_id IS NULL OR (order_id IS NOT NULL AND claim_id IS NULL))",
    )


def downgrade() -> None:
    op.execute("""
        DO $$ BEGIN
            LOCK TABLE return_photos IN ACCESS EXCLUSIVE MODE;
            IF EXISTS (SELECT 1 FROM return_photos WHERE warranty_id IS NOT NULL) THEN
                RAISE EXCEPTION 'Refusing to discard photos of warranty requests';
            END IF;
        END $$
    """)
    op.drop_constraint(op.f("ck_return_photos_subject"), "return_photos", type_="check")
    op.drop_constraint(op.f("ck_return_photos_sent"), "return_photos", type_="check")
    op.drop_index("ix_return_photos_warranty_id", "return_photos")
    op.drop_column("return_photos", "warranty_id")
    op.create_check_constraint(
        "sent",
        "return_photos",
        "(claim_id IS NULL AND trade_in_id IS NULL) OR content IS NOT NULL",
    )
    op.create_check_constraint(
        "subject",
        "return_photos",
        "(claim_id IS NULL OR order_id IS NOT NULL) AND "
        "(order_id IS NULL OR trade_in_id IS NULL)",
    )
