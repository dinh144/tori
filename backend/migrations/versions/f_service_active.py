"""Cho phép hủy kích hoạt các dịch vụ sửa chữa mà không cần xóa lịch sử."""

import sqlalchemy as sa
from alembic import op

revision = "f_service_active"
down_revision = "f_launch"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "services",
        sa.Column(
            "active",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("true"),
        ),
    )


def downgrade() -> None:
    op.drop_column("services", "active")
