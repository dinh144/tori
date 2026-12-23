"""Tell a customer which browsers are signed in to the account."""

import sqlalchemy as sa
from alembic import op

revision = "f_session_devices"
down_revision = "f_return_exchange"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "sessions",
        sa.Column(
            "id", sa.Uuid(), server_default=sa.func.gen_random_uuid(), nullable=False
        ),
    )
    op.create_unique_constraint(op.f("uq_sessions_id"), "sessions", ["id"])
    op.add_column("sessions", sa.Column("browser", sa.Text()))
    op.add_column("sessions", sa.Column("system", sa.Text()))
    for name in ("created_at", "last_used_at"):
        op.add_column(
            "sessions",
            sa.Column(
                name,
                sa.DateTime(timezone=True),
                server_default=sa.func.now(),
                nullable=False,
            ),
        )
    # A session has always lasted seven days from its sign-in.
    op.execute("""
        UPDATE sessions SET created_at = expires_at - interval '7 days',
                            last_used_at = expires_at - interval '7 days'
    """)


def downgrade() -> None:
    # Nobody is signed out: only the description of each session goes.
    op.drop_constraint(op.f("uq_sessions_id"), "sessions", type_="unique")
    for name in ("last_used_at", "created_at", "system", "browser", "id"):
        op.drop_column("sessions", name)
