"""Keep the clock of a simulated delivery."""

import sqlalchemy as sa
from alembic import op

revision = "f_delivery_trips"
down_revision = "f_after_sale"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "delivery_trips",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "shipment_id", sa.Uuid(), sa.ForeignKey("shipments.id"), nullable=False
        ),
        sa.Column("attempt", sa.Integer(), nullable=False),
        sa.Column("place", sa.Text()),
        sa.Column("pace", sa.Text(), nullable=False),
        sa.Column("duration_seconds", sa.Integer(), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("base_seconds", sa.Float(), nullable=False),
        sa.Column("moved_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("speed", sa.Integer(), server_default="1", nullable=False),
        sa.Column("paused", sa.Boolean(), server_default=sa.false(), nullable=False),
        sa.Column("on_way_at", sa.DateTime(timezone=True)),
        sa.Column("near_at", sa.DateTime(timezone=True)),
        sa.Column("arrived_at", sa.DateTime(timezone=True)),
        sa.Column("failed_at", sa.DateTime(timezone=True)),
        sa.Column("failed_reason", sa.Text()),
        sa.Column("revision", sa.Integer(), server_default="1", nullable=False),
        sa.UniqueConstraint("shipment_id", "attempt"),
        sa.CheckConstraint("pace IN ('demo', 'real')", name="pace"),
        sa.CheckConstraint(
            "duration_seconds > 0 AND base_seconds BETWEEN 0 AND duration_seconds "
            "AND speed BETWEEN 1 AND 30",
            name="clock",
        ),
        sa.CheckConstraint(
            "(failed_at IS NULL) = (failed_reason IS NULL)", name="failure"
        ),
    )


def downgrade() -> None:
    op.drop_table("delivery_trips")
