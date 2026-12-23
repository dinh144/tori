"""Note when a session's holder last typed the password."""

import sqlalchemy as sa
from alembic import op

revision = "f_session_proof"
down_revision = "f_warranty_requests"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Existing sessions stay signed in but are not fresh: some came from a provider.
    op.add_column(
        "sessions", sa.Column("proved_at", sa.DateTime(timezone=True), nullable=True)
    )


def downgrade() -> None:
    op.drop_column("sessions", "proved_at")
