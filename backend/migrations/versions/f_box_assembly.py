"""Add optional maker-sourced box contents and assembly notes."""

from alembic import op
from sqlalchemy import Column
from sqlalchemy.dialects.postgresql import JSONB

revision = "f_box_assembly"
down_revision = "f_knowledge_vectors"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("products", Column("box_contents", JSONB))
    op.add_column("products", Column("assembly", JSONB))


def downgrade() -> None:
    op.drop_column("products", "assembly")
    op.drop_column("products", "box_contents")
