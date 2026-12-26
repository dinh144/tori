"""Keep what an invitation to the staff grants, beside its one-time link."""

import sqlalchemy as sa
from alembic import op

revision = "f_staff_invites"
down_revision = "f_warranty_photos"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "staff_invites",
        sa.Column("proof_id", sa.Uuid(), nullable=False),
        sa.Column("role", sa.Text(), nullable=False),
        sa.Column("store_id", sa.Integer(), nullable=True),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column("invited_by", sa.Uuid(), nullable=False),
        sa.Column(
            "invited_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.clock_timestamp(),
            nullable=False,
        ),
        sa.CheckConstraint(
            "role IN ('staff', 'admin')", name=op.f("ck_staff_invites_role")
        ),
        sa.CheckConstraint(
            "(role = 'staff') = (store_id IS NOT NULL)",
            name=op.f("ck_staff_invites_staff_store"),
        ),
        sa.ForeignKeyConstraint(
            ["proof_id"],
            ["mail_proofs.id"],
            name=op.f("fk_staff_invites_proof_id_mail_proofs"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["store_id"],
            ["stores.id"],
            name=op.f("fk_staff_invites_store_id_stores"),
        ),
        sa.ForeignKeyConstraint(
            ["invited_by"],
            ["users.id"],
            name=op.f("fk_staff_invites_invited_by_users"),
        ),
        sa.PrimaryKeyConstraint("proof_id", name=op.f("pk_staff_invites")),
    )
    op.create_index(
        op.f("ix_staff_invites_invited_by"), "staff_invites", ["invited_by"]
    )


def downgrade() -> None:
    # A link without its row would open nothing, and the code before knows no such mail.
    op.execute("DELETE FROM mail_proofs WHERE purpose = 'staff_invite'")
    op.drop_table("staff_invites")
