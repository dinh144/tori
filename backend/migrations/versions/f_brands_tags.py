"""Add brands, product tags, and product tag links for admin management."""

import sqlalchemy as sa
from alembic import op

revision = "f_brands_tags"
down_revision = "f_customer_addresses"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "brands",
        sa.Column("code", sa.Text(), nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column(
            "retired", sa.Boolean(), server_default=sa.text("false"), nullable=False
        ),
        sa.Column("revision", sa.Integer(), server_default="1", nullable=False),
        sa.CheckConstraint("btrim(name) <> ''", name=op.f("ck_brands_name")),
        sa.CheckConstraint("revision > 0", name=op.f("ck_brands_revision")),
        sa.PrimaryKeyConstraint("code", name=op.f("pk_brands")),
    )
    op.create_index(
        "uq_brands_name_lower",
        "brands",
        [sa.literal_column("lower(name)")],
        unique=True,
    )
    op.add_column("products", sa.Column("brand_code", sa.Text(), nullable=True))
    op.create_index(op.f("ix_products_brand_code"), "products", ["brand_code"])
    op.create_foreign_key(
        op.f("fk_products_brand_code_brands"),
        "products",
        "brands",
        ["brand_code"],
        ["code"],
    )
    op.execute("""
        WITH source AS (
            SELECT DISTINCT btrim(provenance ->> 'brand') AS brand_name
            FROM products
            WHERE provenance ->> 'brand' IS NOT NULL
              AND btrim(provenance ->> 'brand') <> ''
        ),
        slugged AS (
            SELECT
                trim(both '-' FROM regexp_replace(lower(brand_name), '[^a-z0-9]+', '-', 'g')) AS code,
                brand_name
            FROM source
        )
        INSERT INTO brands (code, name)
        SELECT code, brand_name
        FROM slugged
        WHERE code <> ''
        ORDER BY code, brand_name
        ON CONFLICT DO NOTHING
    """)
    op.execute("""
        UPDATE products
        SET brand_code = brands.code
        FROM brands
        WHERE products.brand_code IS NULL
          AND products.provenance ->> 'brand' IS NOT NULL
          AND lower(btrim(products.provenance ->> 'brand')) = lower(brands.name)
    """)
    op.create_table(
        "product_tags",
        sa.Column("code", sa.Text(), nullable=False),
        sa.Column("name_vi", sa.Text(), nullable=False),
        sa.Column("name_en", sa.Text(), nullable=False),
        sa.Column(
            "retired", sa.Boolean(), server_default=sa.text("false"), nullable=False
        ),
        sa.Column("revision", sa.Integer(), server_default="1", nullable=False),
        sa.CheckConstraint(
            "btrim(name_vi) <> ''", name=op.f("ck_product_tags_name_vi")
        ),
        sa.CheckConstraint(
            "btrim(name_en) <> ''", name=op.f("ck_product_tags_name_en")
        ),
        sa.CheckConstraint("revision > 0", name=op.f("ck_product_tags_revision")),
        sa.PrimaryKeyConstraint("code", name=op.f("pk_product_tags")),
    )
    op.create_table(
        "product_tag_links",
        sa.Column("product_id", sa.Integer(), nullable=False),
        sa.Column("tag_code", sa.Text(), nullable=False),
        sa.ForeignKeyConstraint(
            ["product_id"],
            ["products.id"],
            name=op.f("fk_product_tag_links_product_id_products"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["tag_code"],
            ["product_tags.code"],
            name=op.f("fk_product_tag_links_tag_code_product_tags"),
        ),
        sa.PrimaryKeyConstraint(
            "product_id", "tag_code", name=op.f("pk_product_tag_links")
        ),
    )
    op.create_index(
        op.f("ix_product_tag_links_tag_code"), "product_tag_links", ["tag_code"]
    )


def downgrade() -> None:
    op.drop_index(op.f("ix_product_tag_links_tag_code"), table_name="product_tag_links")
    op.drop_table("product_tag_links")
    op.drop_table("product_tags")
    op.drop_constraint(
        op.f("fk_products_brand_code_brands"), "products", type_="foreignkey"
    )
    op.drop_index(op.f("ix_products_brand_code"), table_name="products")
    op.drop_column("products", "brand_code")
    op.drop_index("uq_brands_name_lower", table_name="brands")
    op.drop_table("brands")
