"""Cash shifts of a store's till, and the bar code of a variant."""

import sqlalchemy as sa
from alembic import op

revision = "f_counter_sales"
down_revision = "f_review_samples"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Nullable, because the release before this one keeps writing variants.
    op.add_column("variants", sa.Column("barcode", sa.Text()))
    op.create_unique_constraint("uq_variants_barcode", "variants", ["barcode"])
    op.create_table(
        "till_shifts",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("store_id", sa.Integer(), sa.ForeignKey("stores.id"), nullable=False),
        sa.Column(
            "slot_id", sa.Integer(), sa.ForeignKey("pickup_slots.id"), nullable=False
        ),
        sa.Column("opened_by", sa.Uuid(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("opened_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("opening_vnd", sa.BigInteger(), nullable=False),
        sa.Column("closed_by", sa.Uuid(), sa.ForeignKey("users.id")),
        sa.Column("closed_at", sa.DateTime(timezone=True)),
        sa.Column("expected_vnd", sa.BigInteger()),
        sa.Column("counted_vnd", sa.BigInteger()),
        sa.Column("note", sa.Text()),
        sa.UniqueConstraint("slot_id"),
        sa.CheckConstraint("opening_vnd >= 0 AND counted_vnd >= 0", name="counts"),
        sa.CheckConstraint(
            "num_nulls(closed_by, closed_at, expected_vnd, counted_vnd) IN (0, 4)",
            name="closing",
        ),
    )
    op.create_index(
        "uq_till_shifts_open",
        "till_shifts",
        ["store_id"],
        unique=True,
        postgresql_where=sa.text("closed_at IS NULL"),
    )
    op.create_index(
        "ix_till_shifts_store_time", "till_shifts", ["store_id", "opened_at"]
    )


def downgrade() -> None:
    op.execute("""
        DO $$ BEGIN
            LOCK TABLE till_shifts, variants IN ACCESS EXCLUSIVE MODE;
            IF EXISTS (SELECT 1 FROM till_shifts)
                OR EXISTS (SELECT 1 FROM variants WHERE barcode IS NOT NULL) THEN
                RAISE EXCEPTION 'Cannot discard cash counts or bar codes';
            END IF;
        END $$
    """)
    op.drop_table("till_shifts")
    op.drop_constraint("uq_variants_barcode", "variants", type_="unique")
    op.drop_column("variants", "barcode")
