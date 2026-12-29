"""A vector for each text, so that the assistant finds what is closest in meaning.

Needs the pgvector extension, which the pgvector/pgvector image has. The API works the
vectors out by itself after it has started.
"""

from alembic import op

revision = "f_knowledge_vectors"
down_revision = "f_assistant_preferences"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("CREATE EXTENSION IF NOT EXISTS vector")
    op.execute("ALTER TABLE knowledge_texts ADD COLUMN embedding vector(384)")


def downgrade() -> None:
    op.drop_column("knowledge_texts", "embedding")
    op.execute("DROP EXTENSION IF EXISTS vector")
