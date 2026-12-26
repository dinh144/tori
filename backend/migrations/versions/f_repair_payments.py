"""The orders that paid for a finished repair, one at a time."""

import sqlalchemy as sa
from alembic import op

revision = "f_repair_payments"
down_revision = "f_bank_transfer"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "repair_payments",
        sa.Column("order_id", sa.Uuid(), sa.ForeignKey("orders.id"), primary_key=True),
        sa.Column(
            "assessment_id",
            sa.Uuid(),
            sa.ForeignKey("assessments.booking_id"),
            nullable=False,
        ),
        sa.Column(
            "replaced", sa.Boolean(), nullable=False, server_default=sa.text("false")
        ),
    )
    op.create_index(
        op.f("ix_repair_payments_assessment_id"), "repair_payments", ["assessment_id"]
    )
    op.create_index(
        "uq_repair_payments_current",
        "repair_payments",
        ["assessment_id"],
        unique=True,
        postgresql_where=sa.text("NOT replaced"),
    )
    # After a downgrade the paid visits are found again by the order of their work.
    op.execute(
        "INSERT INTO repair_payments (assessment_id, order_id)"
        " SELECT q.assessment_id, b.order_id FROM repair_quotes q"
        " JOIN bookings b ON b.id = q.work_booking_id WHERE b.order_id IS NOT NULL"
    )


def downgrade() -> None:
    # The orders stay, with their money and the visit they carry.
    op.drop_table("repair_payments")
