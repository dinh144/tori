"""One VNPay refund transaction number closes at most one refund."""

import sqlalchemy as sa
from alembic import op

revision = "f_vnpay_refund_number"
down_revision = "f_vnpay"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_index(
        "uq_refund_attempts_vnpay_number",
        "refund_attempts",
        [sa.literal_column("split_part(provider_refund_id, ':', 2)")],
        unique=True,
        postgresql_where=sa.text("provider_refund_id LIKE 'vnpay:%'"),
    )


def downgrade() -> None:
    op.drop_index("uq_refund_attempts_vnpay_number", table_name="refund_attempts")
