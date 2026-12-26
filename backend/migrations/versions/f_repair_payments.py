"""The one order that paid for a finished repair."""

import sqlalchemy as sa
from alembic import op

revision = "f_repair_payments"
down_revision = "f_bank_transfer"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "repair_payments",
        sa.Column(
            "assessment_id",
            sa.Uuid(),
            sa.ForeignKey("assessments.booking_id"),
            primary_key=True,
        ),
        sa.Column(
            "order_id",
            sa.Uuid(),
            sa.ForeignKey("orders.id"),
            nullable=False,
            unique=True,
        ),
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
