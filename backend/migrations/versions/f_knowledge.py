"""What the assistant knows in words, and the questions that lead to it."""

import sqlalchemy as sa
from alembic import op

revision = "f_knowledge"
down_revision = "f_service_active"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("CREATE EXTENSION IF NOT EXISTS pg_trgm")
    op.create_table(
        "knowledge_answers",
        sa.Column("key", sa.Text(), nullable=False),
        sa.Column("title_vi", sa.Text(), nullable=False),
        sa.Column("body_vi", sa.Text(), nullable=False),
        sa.Column("title_en", sa.Text(), nullable=False, server_default=""),
        sa.Column("body_en", sa.Text(), nullable=False, server_default=""),
        sa.Column(
            "published", sa.Boolean(), nullable=False, server_default=sa.text("false")
        ),
        sa.Column("revision", sa.Integer(), nullable=False, server_default="1"),
        sa.CheckConstraint(
            "char_length(title_vi) BETWEEN 1 AND 200 AND char_length(title_en) <= 200",
            name="title",
        ),
        sa.CheckConstraint(
            "char_length(body_vi) BETWEEN 1 AND 2000 AND char_length(body_en) <= 2000",
            name="body",
        ),
        sa.CheckConstraint("revision > 0", name="revision"),
        sa.PrimaryKeyConstraint("key"),
    )
    op.create_table(
        "knowledge_texts",
        sa.Column("id", sa.BigInteger(), nullable=False),
        sa.Column("source", sa.Text(), nullable=False),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column("question", sa.Boolean(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("source", "text"),
    )
    op.create_index(
        op.f("ix_knowledge_texts_text"),
        "knowledge_texts",
        ["text"],
        postgresql_using="gist",
        postgresql_ops={"text": "gist_trgm_ops"},
    )


def downgrade() -> None:
    op.drop_table("knowledge_texts")
    op.drop_table("knowledge_answers")
    op.execute("DROP EXTENSION IF EXISTS pg_trgm")
