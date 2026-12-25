"""Let a card payment be a deposit whose rest is paid at the store."""

import sqlalchemy as sa
from alembic import op

revision = "f_deposit"
down_revision = "f_category_names"
branch_labels = None
depends_on = None

cash = """
    OR (method = 'no_charge' AND state = 'no_charge')
    OR (method IN ('cash_pickup', 'cash_delivery') AND currency = 'VND'
        AND expected_minor > 0 AND state IN ('cash_due', 'cash_received', 'void')
        AND provider_session_id IS NULL AND provider_intent_id IS NULL)
"""


def replace_rules(card: str, open_cash: str) -> None:
    op.drop_constraint(op.f("ck_payments_method"), "payments", type_="check")
    op.create_check_constraint(op.f("ck_payments_method"), "payments", card + cash)
    op.drop_index("ix_payments_cash_due", table_name="payments")
    op.create_index(
        "ix_payments_cash_due",
        "payments",
        ["order_id"],
        postgresql_where=sa.text(open_cash),
    )


def upgrade() -> None:
    replace_rules(
        """(method = 'card' AND expected_minor > 0 AND state <> 'cash_due'
        AND (currency = 'VND' OR state NOT IN ('deposit_paid', 'cash_received', 'void')))""",
        "state IN ('cash_due', 'deposit_paid')",
    )
    # The older app writes no amount: null is the whole item.
    op.add_column("refund_units", sa.Column("amount_minor", sa.BigInteger()))
    op.drop_constraint(op.f("pk_refund_units"), "refund_units", type_="primary")
    op.create_primary_key(
        op.f("pk_refund_units"), "refund_units", ["unit_id", "refund_id"]
    )


def downgrade() -> None:
    op.drop_constraint(op.f("pk_refund_units"), "refund_units", type_="primary")
    op.create_primary_key(op.f("pk_refund_units"), "refund_units", ["unit_id"])
    op.drop_column("refund_units", "amount_minor")
    replace_rules(
        "(method = 'card' AND expected_minor > 0 "
        "AND state NOT IN ('cash_due', 'cash_received', 'void'))",
        "state = 'cash_due'",
    )
