import sqlalchemy as sa
from alembic import op

revision = "f_trade_in_photo_review"
down_revision = "f_pre_owned_bikes"


def photo_fk(*, ondelete: str | None) -> None:
    name = op.f("fk_return_photos_trade_in_id_trade_ins")
    op.drop_constraint(name, "return_photos", type_="foreignkey")
    op.create_foreign_key(
        name, "return_photos", "trade_ins", ["trade_in_id"], ["id"], ondelete=ondelete
    )


def upgrade() -> None:
    op.add_column("trade_ins", sa.Column("photo_findings", sa.ARRAY(sa.Text())))
    photo_fk(ondelete="CASCADE")


def downgrade() -> None:
    photo_fk(ondelete=None)
    op.drop_column("trade_ins", "photo_findings")
