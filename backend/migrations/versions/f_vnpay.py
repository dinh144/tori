"""Accept VNPay as a payment method and capture source, and keep unsettled debits."""

import sqlalchemy as sa
from alembic import op

revision = "f_vnpay"
down_revision = "f_warranty_requests"
branch_labels = None
depends_on = None

card = "(method = 'card' AND expected_minor > 0 AND state NOT IN ('cash_due', 'cash_received', 'void'))"
vnpay = """
    OR (method = 'vnpay' AND currency = 'VND' AND expected_minor > 0
        AND state NOT IN ('cash_due', 'cash_received', 'void'))
"""
other_methods = """
    OR (method = 'no_charge' AND state = 'no_charge')
    OR (method IN ('cash_pickup', 'cash_delivery') AND currency = 'VND'
        AND expected_minor > 0 AND state IN ('cash_due', 'cash_received', 'void')
        AND provider_session_id IS NULL AND provider_intent_id IS NULL)
"""
cash_source = (
    " OR (source = 'cash' AND outcome = 'sale' AND settlement_key LIKE 'cash:%')"
)


def replace(method: str, source: str) -> None:
    op.drop_constraint(op.f("ck_payments_method"), "payments", type_="check")
    op.create_check_constraint(op.f("ck_payments_method"), "payments", method)
    op.drop_constraint(
        op.f("ck_capture_decisions_source"), "capture_decisions", type_="check"
    )
    op.create_check_constraint(
        op.f("ck_capture_decisions_source"), "capture_decisions", source
    )


def upgrade() -> None:
    replace(
        card + vnpay + other_methods,
        "(source = 'stripe' AND settlement_key NOT LIKE 'cash:%'"
        " AND settlement_key NOT LIKE 'vnpay:%')"
        " OR (source = 'vnpay' AND settlement_key LIKE 'vnpay:%')" + cash_source,
    )
    op.create_table(
        "payment_debits",
        sa.Column("order_id", sa.Uuid(), nullable=False),
        sa.Column("number", sa.Text(), nullable=False),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column("provider_amount", sa.BigInteger(), nullable=False),
        sa.Column("bank_reference", sa.Text(), nullable=False),
        sa.Column("final", sa.Boolean(), nullable=False),
        sa.Column(
            "recorded_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("clock_timestamp()"),
            nullable=False,
        ),
        sa.Column("resolved_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "reason IN ('settlement_mismatch', 'second_payment', 'payment_suspected')",
            name=op.f("ck_payment_debits_reason"),
        ),
        sa.ForeignKeyConstraint(
            ["order_id"], ["orders.id"], name=op.f("fk_payment_debits_order_id_orders")
        ),
        sa.PrimaryKeyConstraint(
            "order_id",
            "number",
            "provider_amount",
            "bank_reference",
            name=op.f("pk_payment_debits"),
        ),
    )
    op.add_column("admin_audit_events", sa.Column("note", sa.Text()))
    op.add_column("payments", sa.Column("closed_at", sa.DateTime(timezone=True)))


def downgrade() -> None:
    if op.get_bind().scalar(
        sa.text("SELECT EXISTS (SELECT 1 FROM payments WHERE method = 'vnpay')")
    ):
        raise RuntimeError("Downgrade would lose VNPay order records")
    op.drop_column("payments", "closed_at")
    op.drop_column("admin_audit_events", "note")
    op.drop_table("payment_debits")
    replace(
        card + other_methods,
        "(source = 'stripe' AND settlement_key NOT LIKE 'cash:%')" + cash_source,
    )
