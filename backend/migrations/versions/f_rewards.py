"""Versioned reward terms and immutable points entries."""

import sqlalchemy as sa
from alembic import op

revision = "f_rewards"
down_revision = "f_assistant_corrections"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "reward_rules",
        sa.Column("version", sa.Integer(), primary_key=True),
        sa.Column("earn_vnd", sa.BigInteger()),
        sa.Column("redeem_vnd", sa.BigInteger()),
        sa.Column("min_points", sa.Integer()),
        sa.Column("max_percent", sa.Integer()),
        sa.Column("max_vnd", sa.BigInteger()),
        sa.Column("expires_days", sa.Integer()),
        sa.Column("actor_id", sa.Uuid(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.clock_timestamp(),
            nullable=False,
        ),
        sa.CheckConstraint(
            "num_nulls(earn_vnd, redeem_vnd, min_points, max_percent, max_vnd, "
            "expires_days) IN (0, 6)",
            name="all_terms",
        ),
        sa.CheckConstraint(
            "earn_vnd > 0 AND redeem_vnd > 0 AND min_points > 0 AND max_vnd > 0 "
            "AND max_percent BETWEEN 1 AND 50 AND expires_days BETWEEN 1 AND 3650 "
            "AND redeem_vnd * 10 <= earn_vnd",
            name="terms",
        ),
    )
    op.create_table(
        "reward_accounts",
        sa.Column("user_id", sa.Uuid(), sa.ForeignKey("users.id"), primary_key=True),
    )
    op.create_table(
        "reward_entries",
        sa.Column("key", sa.Text(), primary_key=True),
        sa.Column(
            "user_id",
            sa.Uuid(),
            sa.ForeignKey("reward_accounts.user_id"),
            nullable=False,
        ),
        sa.Column("order_id", sa.Uuid(), sa.ForeignKey("orders.id")),
        sa.Column("source", sa.Text(), sa.ForeignKey("reward_entries.key")),
        sa.Column("kind", sa.Text(), nullable=False),
        sa.Column("points", sa.BigInteger(), nullable=False),
        sa.Column("usable_at", sa.DateTime(timezone=True)),
        sa.Column("expires_at", sa.DateTime(timezone=True)),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.clock_timestamp(),
            nullable=False,
        ),
        sa.CheckConstraint(
            "(order_id IS NULL) = (kind = 'expire')", name="order_event"
        ),
        sa.CheckConstraint(
            "(kind = 'earn' AND points > 0 AND source IS NULL AND usable_at IS NOT NULL "
            "AND expires_at IS NOT NULL AND expires_at > usable_at) OR "
            "(source IS NOT NULL AND usable_at IS NULL AND expires_at IS NULL AND "
            "((kind IN ('redeem', 'expire', 'reverse') AND points < 0) OR "
            "(kind = 'restore' AND points > 0)))",
            name="entry",
        ),
    )
    for column in ("user_id", "order_id", "source"):
        op.create_index(f"ix_reward_entries_{column}", "reward_entries", [column])
    op.execute("""
        CREATE FUNCTION reject_reward_rewrite() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            RAISE EXCEPTION 'Reward history is immutable';
        END;
        $$
    """)
    for table_name in ("reward_rules", "reward_entries"):
        op.execute(f"""
            CREATE TRIGGER reject_reward_rewrite BEFORE UPDATE OR DELETE ON {table_name}
            FOR EACH ROW EXECUTE FUNCTION reject_reward_rewrite()
        """)


def downgrade() -> None:
    op.execute("""
        DO $$ BEGIN
            IF EXISTS (SELECT 1 FROM reward_rules) OR EXISTS (SELECT 1 FROM reward_entries) THEN
                RAISE EXCEPTION 'Refusing to discard reward history';
            END IF;
        END $$
    """)
    for table in ("reward_entries", "reward_accounts", "reward_rules"):
        op.drop_table(table)
    op.execute("DROP FUNCTION reject_reward_rewrite()")
