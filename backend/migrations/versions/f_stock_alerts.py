"""Requests for one mail when a sold-out version can be bought again."""

import sqlalchemy as sa
from alembic import op

revision = "f_stock_alerts"
down_revision = "f_repair_payments"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "stock_alerts",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("email", sa.Text(), nullable=False),
        sa.Column("variant_id", sa.Integer(), nullable=False),
        sa.Column("proof_id", sa.Uuid(), nullable=False),
        sa.Column("locale", sa.Text(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column(
            "queued", sa.Boolean(), server_default=sa.text("false"), nullable=False
        ),
        sa.Column("wait_until", sa.DateTime(timezone=True)),
        sa.CheckConstraint(
            "locale IN ('vi', 'en')", name=op.f("ck_stock_alerts_locale")
        ),
        sa.ForeignKeyConstraint(
            ["variant_id"],
            ["variants.id"],
            name=op.f("fk_stock_alerts_variant_id_variants"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["proof_id"],
            ["mail_proofs.id"],
            name=op.f("fk_stock_alerts_proof_id_mail_proofs"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_stock_alerts")),
        sa.UniqueConstraint("proof_id", name=op.f("uq_stock_alerts_proof_id")),
        sa.UniqueConstraint(
            "email", "variant_id", name=op.f("uq_stock_alerts_email_variant_id")
        ),
    )
    op.create_index(op.f("ix_stock_alerts_variant_id"), "stock_alerts", ["variant_id"])
    op.add_column("mail_proofs", sa.Column("variant_id", sa.Integer()))
    op.create_foreign_key(
        op.f("fk_mail_proofs_variant_id_variants"),
        "mail_proofs",
        "variants",
        ["variant_id"],
        ["id"],
        ondelete="CASCADE",
    )


def downgrade() -> None:
    # The older mail worker does not know these letters.
    op.execute("DELETE FROM mail_proofs WHERE purpose = 'stock_alert'")
    op.drop_constraint(
        op.f("fk_mail_proofs_variant_id_variants"), "mail_proofs", type_="foreignkey"
    )
    op.drop_column("mail_proofs", "variant_id")
    op.drop_index(op.f("ix_stock_alerts_variant_id"), table_name="stock_alerts")
    op.drop_table("stock_alerts")
