"""Keep bank report pairs and refund event dates."""

import sqlalchemy as sa
from alembic import op

revision = "f_money_event_dates"
down_revision = "f_workshop_reminders"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("bank_transfers", sa.Column("other_report_id", sa.Text()))
    op.create_unique_constraint(
        "uq_bank_transfers_other_report_id", "bank_transfers", ["other_report_id"]
    )
    op.add_column(
        "refund_attempts", sa.Column("succeeded_at", sa.DateTime(timezone=True))
    )
    op.add_column("refunds", sa.Column("created_at", sa.DateTime(timezone=True)))
    # Legacy rows only have submission or retry dates.
    op.execute("""
        UPDATE refunds AS r
        SET created_at = LEAST(
            r.next_attempt_at,
            (SELECT min(a.first_sent_at) FROM refund_attempts AS a
             WHERE a.refund_id = r.id)
        )
    """)
    op.alter_column(
        "refunds",
        "created_at",
        nullable=False,
        server_default=sa.func.clock_timestamp(),
    )


def downgrade() -> None:
    op.drop_column("refunds", "created_at")
    op.drop_column("refund_attempts", "succeeded_at")
    op.drop_column("bank_transfers", "other_report_id")
