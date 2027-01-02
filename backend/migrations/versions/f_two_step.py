"""Store optional two-step factors and limited sign-in challenges."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "f_two_step"
down_revision = "f_push_subscriptions"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "two_step_factors",
        sa.Column(
            "user_id",
            sa.Uuid(),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column("encrypted_secret", sa.LargeBinary(), nullable=False),
        sa.Column("last_accepted_step", sa.BigInteger(), nullable=True),
        sa.Column(
            "recovery_hashes",
            postgresql.JSONB(),
            server_default=sa.text("'[]'::jsonb"),
            nullable=False,
        ),
    )
    op.create_table(
        "two_step_challenges",
        sa.Column("token_hash", sa.LargeBinary(), primary_key=True),
        sa.Column(
            "user_id",
            sa.Uuid(),
            sa.ForeignKey("two_step_factors.user_id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("password_proved", sa.Boolean(), nullable=False),
    )
    op.create_index(
        "ix_two_step_challenges_user_id", "two_step_challenges", ["user_id"]
    )
    op.create_index(
        "ix_two_step_challenges_expires_at", "two_step_challenges", ["expires_at"]
    )


def downgrade() -> None:
    op.execute("""
        DO $$ BEGIN
            LOCK TABLE two_step_factors, two_step_challenges IN ACCESS EXCLUSIVE MODE;
            IF EXISTS (
                SELECT FROM two_step_factors WHERE last_accepted_step IS NOT NULL
            ) THEN
                RAISE EXCEPTION 'Cannot downgrade while two-step enrollment exists. '
                    'Downgrade would discard two-step sign-in factors';
            END IF;
        END $$
    """)
    op.drop_table("two_step_challenges")
    op.drop_table("two_step_factors")
