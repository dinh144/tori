"""Warranty requests for a received bike or part."""

import sqlalchemy as sa
from alembic import op

revision = "f_warranty_requests"
down_revision = "f_frame_serials"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "warranty_requests",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("order_id", sa.Uuid(), sa.ForeignKey("orders.id"), nullable=False),
        sa.Column(
            "unit_id", sa.Uuid(), sa.ForeignKey("order_units.id"), nullable=False
        ),
        sa.Column("status", sa.Text(), nullable=False),
        sa.Column("fault", sa.Text(), nullable=False),
        sa.Column("note", sa.Text()),
        sa.Column("requested_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "status IN ('requested', 'accepted', 'refused', 'sent_to_brand',"
            " 'repaired', 'closed')",
            name="status",
        ),
        sa.CheckConstraint("status <> 'refused' OR note IS NOT NULL", name="refusal"),
    )
    for column in ("order_id", "unit_id"):
        op.create_index(f"ix_warranty_requests_{column}", "warranty_requests", [column])
    op.create_index(
        "uq_warranty_requests_open_unit",
        "warranty_requests",
        ["unit_id"],
        unique=True,
        postgresql_where=sa.text("status NOT IN ('refused', 'closed')"),
    )


def downgrade() -> None:
    op.execute("""
        DO $$ BEGIN
            IF EXISTS (SELECT 1 FROM warranty_requests) THEN
                RAISE EXCEPTION 'Refusing to discard warranty requests';
            END IF;
        END $$
    """)
    op.drop_table("warranty_requests")
