"""Clear the reasons of role changes of accounts deleted before deletion did so."""

from alembic import op

revision = "f_role_reasons"
down_revision = "f_deposit"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        UPDATE desk_role_changes
        SET reason = '[deleted]'
        FROM account_deletions
        WHERE account_deletions.user_id = desk_role_changes.user_id
            AND account_deletions.confirmed_at IS NOT NULL
            AND desk_role_changes.reason <> '[deleted]'
    """)


def downgrade() -> None:
    """The words are gone for good; the older release reads the marker as text."""
