"""Accept VNPay as a payment method and as the source of a capture."""

import sqlalchemy as sa
from alembic import op

revision = "f_vnpay"
down_revision = "f_rewards"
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


def downgrade() -> None:
    if op.get_bind().scalar(
        sa.text("SELECT EXISTS (SELECT 1 FROM payments WHERE method = 'vnpay')")
    ):
        raise RuntimeError("Downgrade would lose VNPay order records")
    replace(
        card + other_methods,
        "(source = 'stripe' AND settlement_key NOT LIKE 'cash:%')" + cash_source,
    )
