"""The last day of a trade-in quote, and large quotes that wait for an administrator."""

import sqlalchemy as sa
from alembic import op

revision = "f_trade_in_rules"
down_revision = "f_delivery_trips"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Null on a quote means 30 days after its last change: the release before this
    # one writes quotes without a date.
    op.add_column("trade_ins", sa.Column("expires_at", sa.DateTime(timezone=True)))
    op.execute("""
        UPDATE trade_ins SET expires_at = quoted.ends
        FROM (
            SELECT trade_ins.id,
                   COALESCE(max(event.occurred_at), trade_ins.updated_at)
                       + interval '30 days' AS ends
            FROM trade_ins
            LEFT JOIN admin_audit_events AS event
                ON event.action = 'trade_in.quote'
                AND event.subject_id = trade_ins.id::text
            GROUP BY trade_ins.id
        ) AS quoted
        WHERE quoted.id = trade_ins.id AND trade_ins.status = 'quoted'
    """)
    # A quote that would already be over gets 30 days from now instead.
    op.execute("""
        UPDATE trade_ins SET expires_at = now() + interval '30 days'
        WHERE expires_at <= now()
    """)
    op.add_column("trade_ins", sa.Column("proposed_vnd", sa.BigInteger()))
    op.add_column("trade_ins", sa.Column("proposed_note", sa.Text()))
    op.add_column(
        "trade_ins", sa.Column("proposed_by", sa.Uuid(), sa.ForeignKey("users.id"))
    )
    op.create_check_constraint(
        "proposal",
        "trade_ins",
        "(proposed_vnd IS NULL) = (proposed_by IS NULL) AND "
        "(proposed_vnd IS NULL OR proposed_vnd BETWEEN 1 AND 99999999)",
    )


def downgrade() -> None:
    op.drop_constraint(op.f("ck_trade_ins_proposal"), "trade_ins", type_="check")
    op.drop_column("trade_ins", "proposed_by")
    op.drop_column("trade_ins", "proposed_note")
    op.drop_column("trade_ins", "proposed_vnd")
    op.drop_column("trade_ins", "expires_at")
