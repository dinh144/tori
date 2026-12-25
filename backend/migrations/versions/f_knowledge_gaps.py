"""Questions that the assistant could not answer, for staff to teach it."""

import sqlalchemy as sa
from alembic import op

revision = "f_knowledge_gaps"
down_revision = "f_knowledge_vectors"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "knowledge_gaps",
        sa.Column("id", sa.BigInteger(), nullable=False),
        sa.Column("turn_id", sa.Uuid(), nullable=False),
        # Whose it is, so that it goes with their account or their chat.
        sa.Column("user_id", sa.Uuid()),
        sa.Column("guest_id", sa.Uuid()),
        sa.Column("question", sa.Text(), nullable=False),
        sa.Column("before", sa.Text()),
        sa.Column("answer", sa.Text(), nullable=False),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column(
            "resolved", sa.Boolean(), nullable=False, server_default=sa.text("false")
        ),
        sa.CheckConstraint(
            "reason IN ('unknown', 'handover', 'fallback', 'unhelpful')", name="reason"
        ),
        # The turns go after 90 days, and the text of their questions with them.
        sa.ForeignKeyConstraint(
            ["turn_id"], ["assistant_turns.id"], ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"]),
        sa.ForeignKeyConstraint(
            ["guest_id"], ["guest_sessions.id"], ondelete="SET NULL"
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("turn_id"),
    )
    for name in ("user_id", "guest_id"):
        op.create_index(op.f(f"ix_knowledge_gaps_{name}"), "knowledge_gaps", [name])
    op.add_column("assistant_exchanges", sa.Column("turn_id", sa.Uuid()))


def downgrade() -> None:
    op.drop_column("assistant_exchanges", "turn_id")
    op.drop_table("knowledge_gaps")
