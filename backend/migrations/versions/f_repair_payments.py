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
    # Until now nobody recorded the cash of a repair: work that is finished already
    # may be paid or not. The default keeps the older release able to write quotes.
    op.add_column(
        "repair_quotes",
        sa.Column(
            "payment_untracked",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("false"),
        ),
    )
    op.execute(
        "UPDATE repair_quotes q SET payment_untracked = true FROM bookings b"
        " WHERE b.id = q.work_booking_id AND b.state = 'completed'"
        " AND b.reason = 'finished' AND b.order_id IS NULL"
    )


def downgrade() -> None:
    # The orders stay, with their money and the visit they carry.
    op.drop_column("repair_quotes", "payment_untracked")
    op.drop_table("repair_payments")
