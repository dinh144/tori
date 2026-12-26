"""Keep the name and the values of each admin change."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "f_change_log"
down_revision = "f_product_videos"


def upgrade() -> None:
    # Older rows keep NULL: nobody recorded their values, and the log is append-only.
    op.add_column("admin_audit_events", sa.Column("order_id", sa.Uuid()))
    op.add_column("admin_audit_events", sa.Column("target", postgresql.JSONB()))
    op.add_column("admin_audit_events", sa.Column("changes", postgresql.JSONB()))
    op.add_column("admin_audit_events", sa.Column("reason_ref", sa.Text()))


def downgrade() -> None:
    for name in ("reason_ref", "changes", "target", "order_id"):
        op.drop_column("admin_audit_events", name)
