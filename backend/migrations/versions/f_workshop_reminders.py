"""Separate workshop reminders from jobs understood by older mail workers."""

from alembic import op

revision = "f_workshop_reminders"
down_revision = "f_two_step"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        UPDATE outbox_jobs AS job
        SET kind = 'remind_workshop'
        FROM bookings AS booking
        WHERE job.kind = 'remind_test_ride'
          AND job.payload->>'booking_id' = booking.id::text
          AND booking.service_code <> 'test-ride'
    """)


def downgrade() -> None:
    op.execute("""
        UPDATE outbox_jobs SET kind = 'remind_test_ride'
        WHERE kind = 'remind_workshop'
    """)
