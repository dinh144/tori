"""Let the staff order list and its search read an index, not every order."""

from alembic import op

revision = "f_full_shop_indexes"
down_revision = "f_repair_payments"
branch_labels = None
depends_on = None

accents = "àáảãạăằắẳẵặâầấẩẫậèéẻẽẹêềếểễệìíỉĩịòóỏõọôồốổỗộơờớởỡợùúủũụưừứửữựỳýỷỹỵđ"
unaccented = "a" * 17 + "e" * 11 + "i" * 5 + "o" * 17 + "u" * 11 + "y" * 5 + "d"


def upgrade() -> None:
    # Immutable: the shop always writes this time with its offset, so no setting of the
    # session changes what it means.
    op.execute("""
        CREATE FUNCTION order_placed_at(snapshot jsonb) RETURNS timestamptz
        LANGUAGE sql IMMUTABLE PARALLEL SAFE
        RETURN (snapshot ->> 'reserved_at')::timestamptz
    """)
    op.execute("""
        CREATE INDEX ix_orders_placed_at
        ON orders (order_placed_at(snapshot) DESC NULLS LAST, id)
    """)
    op.execute(f"""
        CREATE INDEX ix_orders_search ON orders USING gin (
            (id::text) gin_trgm_ops,
            (snapshot['contact'] ->> 'email') gin_trgm_ops,
            (snapshot['contact'] ->> 'phone') gin_trgm_ops,
            translate(lower(normalize(snapshot['contact'] ->> 'name')),
                '{accents}', '{unaccented}') gin_trgm_ops,
            regexp_replace(snapshot['contact'] ->> 'phone',
                '[^0-9]', '', 'g') gin_trgm_ops
        )
    """)
    # The planner knows how rare a search word is only after it has read the new index.
    op.execute("ANALYZE orders")


def downgrade() -> None:
    op.execute("DROP INDEX ix_orders_search")
    op.execute("DROP INDEX ix_orders_placed_at")
    op.execute("DROP FUNCTION order_placed_at(jsonb)")
