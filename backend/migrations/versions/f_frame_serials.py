"""Frame serials recorded at handover, with every correction kept."""

import sqlalchemy as sa
from alembic import op

revision = "f_frame_serials"
down_revision = "f_account_deletion"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "frame_serials",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "unit_id", sa.Uuid(), sa.ForeignKey("order_units.id"), nullable=False
        ),
        sa.Column("brand", sa.Text(), nullable=False),
        sa.Column("serial", sa.Text(), nullable=False),
        sa.Column("reason", sa.Text()),
        sa.Column("actor_id", sa.Uuid(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("store_id", sa.Integer(), sa.ForeignKey("stores.id"), nullable=False),
        sa.Column(
            "recorded_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.clock_timestamp(),
            nullable=False,
        ),
        sa.Column(
            "holds", sa.Boolean(), server_default=sa.text("true"), nullable=False
        ),
    )
    op.create_index("ix_frame_serials_unit_id", "frame_serials", ["unit_id"])
    op.create_index(
        "uq_frame_serials_unit",
        "frame_serials",
        ["unit_id"],
        unique=True,
        postgresql_where=sa.text("holds"),
    )
    op.create_index(
        "uq_frame_serials_brand_serial",
        "frame_serials",
        [sa.text("lower(brand)"), "serial"],
        unique=True,
        postgresql_where=sa.text("holds"),
    )
    op.execute("""
        CREATE FUNCTION keep_frame_serials() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            IF TG_OP = 'UPDATE' AND OLD.holds AND NOT NEW.holds
                AND to_jsonb(NEW) - 'holds' = to_jsonb(OLD) - 'holds' THEN
                RETURN NEW;
            END IF;
            RAISE EXCEPTION 'Frame serial history is immutable';
        END;
        $$
    """)
    op.execute("""
        CREATE TRIGGER keep_frame_serials BEFORE UPDATE OR DELETE ON frame_serials
        FOR EACH ROW EXECUTE FUNCTION keep_frame_serials()
    """)


def downgrade() -> None:
    op.execute("""
        DO $$ BEGIN
            IF EXISTS (SELECT 1 FROM frame_serials) THEN
                RAISE EXCEPTION 'Refusing to discard frame serials';
            END IF;
        END $$
    """)
    op.drop_table("frame_serials")
    op.execute("DROP FUNCTION keep_frame_serials()")
