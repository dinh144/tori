"""Merge the store information and Topeak price migration heads."""

revision = "f_merge_store_info_topeak"
down_revision = ("f_merge_pre_owned_store_info", "f_topeak_price")
branch_labels = None
depends_on = None


def upgrade() -> None:
    pass


def downgrade() -> None:
    pass
