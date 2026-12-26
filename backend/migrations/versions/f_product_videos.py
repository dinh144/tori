"""Store at most one official maker video per product."""

import sqlalchemy as sa
from alembic import op

revision = "f_product_videos"
down_revision = "f_role_reasons"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "product_videos",
        sa.Column("product_id", sa.Integer(), nullable=False),
        sa.Column("provider", sa.Text(), nullable=False),
        sa.Column("source_url", sa.Text(), nullable=False),
        sa.Column("embed_url", sa.Text(), nullable=False),
        sa.Column("title_vi", sa.Text(), nullable=False),
        sa.Column("title_en", sa.Text(), nullable=False),
        sa.Column("poster_path", sa.Text(), nullable=True),
        sa.Column("rights_record", sa.Text(), nullable=False),
        sa.Column("revision", sa.Integer(), server_default="1", nullable=False),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.CheckConstraint(
            "provider IN ('self', 'youtube', 'vimeo')",
            name=op.f("ck_product_videos_provider"),
        ),
        sa.CheckConstraint(
            "btrim(source_url) <> ''", name=op.f("ck_product_videos_source_url")
        ),
        sa.CheckConstraint(
            "btrim(embed_url) <> ''", name=op.f("ck_product_videos_embed_url")
        ),
        sa.CheckConstraint(
            "char_length(btrim(title_vi)) BETWEEN 1 AND 200",
            name=op.f("ck_product_videos_title_vi"),
        ),
        sa.CheckConstraint(
            "char_length(btrim(title_en)) BETWEEN 1 AND 200",
            name=op.f("ck_product_videos_title_en"),
        ),
        sa.CheckConstraint(
            "char_length(btrim(rights_record)) BETWEEN 1 AND 300",
            name=op.f("ck_product_videos_rights_record"),
        ),
        sa.CheckConstraint("revision > 0", name=op.f("ck_product_videos_revision")),
        sa.ForeignKeyConstraint(
            ["product_id"],
            ["products.id"],
            name=op.f("fk_product_videos_product_id_products"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("product_id", name=op.f("pk_product_videos")),
    )


def downgrade() -> None:
    op.drop_table("product_videos")
