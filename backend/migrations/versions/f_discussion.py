"""Questions, comments and reports of bad content."""

from typing import Any

import sqlalchemy as sa
from alembic import op

revision = "f_discussion"
down_revision = "f_knowledge_plain"
branch_labels = None
depends_on = None


def user(name: str, *, nullable: bool = False) -> sa.Column[Any]:
    cascade = None if nullable else "CASCADE"
    return sa.Column(
        name,
        sa.Uuid(),
        sa.ForeignKey("users.id", ondelete=cascade),
        nullable=nullable,
    )


def place(name: str, column: str, kind: sa.types.TypeEngine[Any]) -> sa.Column[Any]:
    return sa.Column(name, kind, sa.ForeignKey(column, ondelete="CASCADE"))


def moment(name: str, *, now: bool = False) -> sa.Column[Any]:
    return sa.Column(
        name,
        sa.DateTime(timezone=True),
        server_default=sa.func.clock_timestamp() if now else None,
        nullable=not now,
    )


def upgrade() -> None:
    op.add_column(
        "review_changes",
        sa.Column(
            "for_author", sa.Boolean(), server_default=sa.false(), nullable=False
        ),
    )
    op.create_table(
        "discussion_posts",
        sa.Column("id", sa.Uuid(), primary_key=True),
        user("author_id"),
        place("product_id", "products.id", sa.Integer()),
        place("journal_slug", "journal_posts.slug", sa.Text()),
        place("build_id", "launch_builds.id", sa.Uuid()),
        sa.Column("author", sa.Text()),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column("answer", sa.Text()),
        user("answered_by", nullable=True),
        moment("answered_at"),
        sa.Column("hidden", sa.Boolean(), server_default=sa.false(), nullable=False),
        sa.Column("moderation_reason", sa.Text()),
        user("moderated_by", nullable=True),
        moment("moderated_at"),
        moment("created_at", now=True),
        sa.CheckConstraint(
            "num_nonnulls(product_id, journal_slug, build_id) = 1", name="place"
        ),
        sa.CheckConstraint("char_length(body) BETWEEN 1 AND 1000", name="body"),
        sa.CheckConstraint(
            "(answer IS NULL) = (answered_by IS NULL)"
            " AND (answer IS NULL) = (answered_at IS NULL)"
            " AND (answer IS NULL OR product_id IS NOT NULL)",
            name="answer",
        ),
        sa.CheckConstraint(
            "(moderation_reason IS NULL) = (moderated_by IS NULL)"
            " AND (moderation_reason IS NULL) = (moderated_at IS NULL)"
            " AND (NOT hidden OR moderation_reason IS NOT NULL)",
            name="moderated",
        ),
    )
    for column in ("author_id", "product_id", "journal_slug", "build_id"):
        op.create_index(f"ix_discussion_posts_{column}", "discussion_posts", [column])
    op.create_table(
        "content_reports",
        sa.Column("id", sa.Uuid(), primary_key=True),
        user("reporter_id"),
        place("post_id", "discussion_posts.id", sa.Uuid()),
        place("review_id", "reviews.id", sa.Uuid()),
        place("build_id", "launch_builds.id", sa.Uuid()),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column("note", sa.Text()),
        moment("created_at", now=True),
        user("decided_by", nullable=True),
        moment("decided_at"),
        sa.Column("decision_reason", sa.Text()),
        sa.CheckConstraint(
            "num_nonnulls(post_id, review_id, build_id) = 1", name="what"
        ),
        sa.CheckConstraint(
            "reason IN ('spam', 'abuse', 'personal', 'misleading', 'other')",
            name="reason",
        ),
        sa.CheckConstraint("char_length(note) BETWEEN 1 AND 500", name="note"),
        sa.CheckConstraint(
            "(decided_at IS NULL) = (decided_by IS NULL)"
            " AND (decided_at IS NULL) = (decision_reason IS NULL)",
            name="decided",
        ),
        sa.UniqueConstraint("reporter_id", "post_id"),
        sa.UniqueConstraint("reporter_id", "review_id"),
        sa.UniqueConstraint("reporter_id", "build_id"),
    )
    for column in ("post_id", "review_id", "build_id"):
        op.create_index(f"ix_content_reports_{column}", "content_reports", [column])


def downgrade() -> None:
    op.execute("""
        DO $$ BEGIN
            LOCK TABLE discussion_posts, content_reports IN ACCESS EXCLUSIVE MODE;
            IF EXISTS (SELECT 1 FROM discussion_posts)
                OR EXISTS (SELECT 1 FROM content_reports) THEN
                RAISE EXCEPTION 'Cannot discard what customers wrote';
            END IF;
        END $$
    """)
    op.drop_table("content_reports")
    op.drop_table("discussion_posts")
    op.drop_column("review_changes", "for_author")
