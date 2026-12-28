"""Products that customers keep, and the notices behind the bell."""

import sqlalchemy as sa
from alembic import op

revision = "f_favourites"
down_revision = "f_group_rides"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "favourites",
        sa.Column(
            "user_id",
            sa.Uuid(),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column(
            "product_id",
            sa.Integer(),
            sa.ForeignKey("products.id", ondelete="CASCADE"),
            primary_key=True,
            index=True,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
    )
    op.create_table(
        "notices",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("user_id", sa.Uuid(), nullable=False, index=True),
        sa.Column("kind", sa.Text(), nullable=False),
        sa.Column("reference", sa.Uuid()),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.clock_timestamp(),
            nullable=False,
        ),
        sa.Column("read_at", sa.DateTime(timezone=True)),
    )


def downgrade() -> None:
    # Notices are news of what stays in other tables, so a rollback may drop them.
    op.execute("""
        DO $$ BEGIN
            LOCK TABLE favourites IN ACCESS EXCLUSIVE MODE;
            IF EXISTS (SELECT 1 FROM favourites) THEN
                RAISE EXCEPTION 'Cannot discard the favourites of customers';
            END IF;
        END $$
    """)
    op.drop_table("notices")
    op.drop_table("favourites")
