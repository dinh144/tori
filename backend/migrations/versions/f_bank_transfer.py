"""Orders paid by bank transfer, and every transfer that came in."""

import sqlalchemy as sa
from alembic import op

revision = "f_bank_transfer"
down_revision = "f_counter_sales"
branch_labels = None
depends_on = None

old_method = """
    (method = 'card' AND expected_minor > 0 AND state <> 'cash_due'
        AND (currency = 'VND' OR state NOT IN ('deposit_paid', 'cash_received', 'void')))
    OR (method = 'no_charge' AND state = 'no_charge')
    OR (method IN ('cash_pickup', 'cash_delivery') AND currency = 'VND'
        AND expected_minor > 0 AND state IN ('cash_due', 'cash_received', 'void')
        AND provider_session_id IS NULL AND provider_intent_id IS NULL)
"""
new_method = (
    old_method
    + """
    OR (method = 'bank_transfer' AND currency = 'VND'
        AND expected_minor > 0 AND state IN ('pending', 'captured', 'closed', 'reversal_due')
        AND provider_session_id IS NULL AND provider_intent_id IS NULL)
"""
)
old_source = """
    (source = 'stripe' AND settlement_key NOT LIKE 'cash:%')
    OR (source = 'cash' AND outcome = 'sale' AND settlement_key LIKE 'cash:%')
"""
new_source = """
    (source = 'stripe' AND settlement_key NOT LIKE 'cash:%' AND settlement_key NOT LIKE 'bank:%')
    OR (source = 'cash' AND outcome = 'sale' AND settlement_key LIKE 'cash:%')
    OR (source = 'bank' AND settlement_key LIKE 'bank:%')
"""


def replace_checks(method: str, source: str) -> None:
    for table, name, rule in (
        ("payments", "ck_payments_method", method),
        ("capture_decisions", "ck_capture_decisions_source", source),
    ):
        op.drop_constraint(op.f(name), table, type_="check")
        op.create_check_constraint(op.f(name), table, rule)


def upgrade() -> None:
    replace_checks(new_method, new_source)
    op.create_table(
        "bank_transfers",
        sa.Column("id", sa.Text(), nullable=False),
        sa.Column("reference", sa.Text(), nullable=False),
        sa.Column("amount_minor", sa.BigInteger(), nullable=False),
        sa.Column("transferred_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "received_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.clock_timestamp(),
            nullable=False,
        ),
        sa.Column("order_id", sa.Uuid(), nullable=True),
        sa.Column("content", sa.Text(), nullable=True),
        sa.Column("outcome", sa.Text(), nullable=False),
        sa.CheckConstraint(
            "amount_minor > 0", name=op.f("ck_bank_transfers_positive_amount")
        ),
        sa.CheckConstraint(
            """
            (order_id IS NOT NULL AND content IS NULL
                AND outcome IN ('paid', 'wrong_amount', 'late', 'second', 'not_kept'))
            OR (order_id IS NULL AND content IS NOT NULL AND outcome = 'unmatched')
            OR (order_id IS NULL AND content IS NULL
                AND outcome IN ('returned', 'not_an_order'))
            """,
            name=op.f("ck_bank_transfers_outcome"),
        ),
        sa.ForeignKeyConstraint(
            ["order_id"], ["orders.id"], name=op.f("fk_bank_transfers_order_id_orders")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_bank_transfers")),
    )
    for column in ("order_id", "reference"):
        op.create_index(op.f(f"ix_bank_transfers_{column}"), "bank_transfers", [column])


def downgrade() -> None:
    op.execute("""
        DO $$ BEGIN
            LOCK TABLE payments, bank_transfers IN ACCESS EXCLUSIVE MODE;
            IF EXISTS (SELECT 1 FROM payments WHERE method = 'bank_transfer')
                OR EXISTS (SELECT 1 FROM bank_transfers) THEN
                RAISE EXCEPTION 'Downgrade would lose bank transfer records';
            END IF;
        END $$
    """)
    op.drop_table("bank_transfers")
    replace_checks(old_method, old_source)
