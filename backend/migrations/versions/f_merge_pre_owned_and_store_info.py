"""Merge the pre-owned and store information migration heads."""

revision = "f_merge_pre_owned_store_info"
down_revision = ("f_pre_owned_bikes", "f_store_info")
branch_labels = None
depends_on = None


def upgrade() -> None:
    pass


def downgrade() -> None:
    pass
