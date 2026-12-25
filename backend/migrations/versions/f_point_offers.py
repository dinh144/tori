"""Extra points for customers with a reason, within a budget."""

import sqlalchemy as sa
from alembic import op

revision = "f_point_offers"
down_revision = "f_product_views"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "point_offers",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("rule", sa.Text(), nullable=False),
        sa.Column("service_code", sa.Text(), sa.ForeignKey("services.code")),
        sa.Column("after_days", sa.Integer(), nullable=False),
        sa.Column("min_vnd", sa.BigInteger()),
        sa.Column("points", sa.Integer(), nullable=False),
        sa.Column("budget_points", sa.Integer(), nullable=False),
        sa.Column("used_points", sa.Integer(), server_default="0", nullable=False),
        sa.Column("starts_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("ends_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("active", sa.Boolean(), nullable=False),
        sa.Column("revision", sa.Integer(), server_default="1", nullable=False),
        sa.CheckConstraint(
            "(rule = 'service_due' AND service_code IS NOT NULL AND min_vnd IS NULL) "
            "OR (rule = 'comeback' AND service_code IS NULL AND min_vnd IS NOT NULL "
            "AND min_vnd > 0)",
            name="rule",
        ),
        sa.CheckConstraint(
            "after_days > 0 AND points > 0 AND starts_at < ends_at", name="terms"
        ),
        sa.CheckConstraint(
            "used_points >= 0 AND used_points <= budget_points", name="budget"
        ),
    )
    op.create_table(
        "point_claims",
        sa.Column(
            "offer_id", sa.Integer(), sa.ForeignKey("point_offers.id"), primary_key=True
        ),
        sa.Column(
            "user_id",
            sa.Uuid(),
            sa.ForeignKey("reward_accounts.user_id"),
            primary_key=True,
        ),
        sa.Column(
            "order_id",
            sa.Uuid(),
            sa.ForeignKey("orders.id"),
            nullable=False,
            unique=True,
        ),
        sa.Column("points", sa.Integer(), nullable=False),
        sa.CheckConstraint("points > 0", name="points"),
    )
    op.add_column(
        "reward_accounts",
        sa.Column("offers", sa.Boolean(), server_default=sa.true(), nullable=False),
    )


def downgrade() -> None:
    op.execute("""
        DO $$ BEGIN
            LOCK TABLE point_offers, reward_accounts IN ACCESS EXCLUSIVE MODE;
            IF EXISTS (SELECT 1 FROM point_offers)
                OR EXISTS (SELECT 1 FROM reward_accounts WHERE NOT offers) THEN
                RAISE EXCEPTION 'Refusing to discard point offers';
            END IF;
        END $$
    """)
    op.drop_column("reward_accounts", "offers")
    op.drop_table("point_claims")
    op.drop_table("point_offers")
