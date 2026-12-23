"""Requests to delete an account, kept as the record of who confirmed them."""

import sqlalchemy as sa
from alembic import op

revision = "f_account_deletion"
down_revision = "f_session_devices"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "account_deletions",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("user_id", sa.Uuid(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column(
            "requested_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.clock_timestamp(),
            nullable=False,
        ),
        sa.Column("withdrawn_at", sa.DateTime(timezone=True)),
        sa.Column("confirmed_at", sa.DateTime(timezone=True)),
        sa.Column("confirmed_by", sa.Uuid(), sa.ForeignKey("users.id")),
        sa.CheckConstraint(
            "(confirmed_at IS NULL) = (confirmed_by IS NULL) "
            "AND num_nonnulls(withdrawn_at, confirmed_at) <= 1",
            name="outcome",
        ),
    )
    op.create_index(
        "uq_account_deletions_open",
        "account_deletions",
        ["user_id"],
        unique=True,
        postgresql_where=sa.text("withdrawn_at IS NULL AND confirmed_at IS NULL"),
    )


def downgrade() -> None:
    op.execute("""
        DO $$ BEGIN
            LOCK TABLE account_deletions IN ACCESS EXCLUSIVE MODE;
            IF EXISTS (SELECT 1 FROM account_deletions) THEN
                RAISE EXCEPTION 'Cannot discard account deletions';
            END IF;
        END $$
    """)
    op.drop_table("account_deletions")
