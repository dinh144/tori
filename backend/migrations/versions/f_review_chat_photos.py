"""Let reviews and chat messages keep photos, in the table that holds the others."""

import sqlalchemy as sa
from alembic import op

revision = "f_review_chat_photos"
down_revision = "f_favourites"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "return_photos",
        sa.Column(
            "review_id", sa.Uuid(), sa.ForeignKey("reviews.id", ondelete="CASCADE")
        ),
    )
    op.add_column("return_photos", sa.Column("thread_id", sa.Uuid()))
    op.add_column("return_photos", sa.Column("message_seq", sa.Integer()))
    op.create_foreign_key(
        op.f("fk_return_photos_thread_id_message_seq_support_messages"),
        "return_photos",
        "support_messages",
        ["thread_id", "message_seq"],
        ["thread_id", "seq"],
        ondelete="CASCADE",
    )
    op.create_index("ix_return_photos_review_id", "return_photos", ["review_id"])
    op.create_index(
        "ix_return_photos_thread_id", "return_photos", ["thread_id", "message_seq"]
    )
    op.drop_constraint(op.f("ck_return_photos_sent"), "return_photos", type_="check")
    op.drop_constraint(op.f("ck_return_photos_subject"), "return_photos", type_="check")
    op.create_check_constraint(
        "sent",
        "return_photos",
        "(claim_id IS NULL AND trade_in_id IS NULL AND warranty_id IS NULL "
        "AND review_id IS NULL AND thread_id IS NULL) OR content IS NOT NULL",
    )
    op.create_check_constraint(
        "subject",
        "return_photos",
        "(claim_id IS NULL OR order_id IS NOT NULL) AND "
        "(order_id IS NULL OR trade_in_id IS NULL) AND "
        "(warranty_id IS NULL OR (order_id IS NOT NULL AND claim_id IS NULL)) AND "
        "(review_id IS NULL OR "
        "(order_id IS NULL AND trade_in_id IS NULL AND thread_id IS NULL)) AND "
        "(thread_id IS NULL OR (order_id IS NULL AND trade_in_id IS NULL)) AND "
        "(thread_id IS NULL) = (message_seq IS NULL)",
    )


def downgrade() -> None:
    op.execute("""
        DO $$ BEGIN
            LOCK TABLE return_photos IN ACCESS EXCLUSIVE MODE;
            IF EXISTS (SELECT 1 FROM return_photos
                       WHERE review_id IS NOT NULL OR thread_id IS NOT NULL) THEN
                RAISE EXCEPTION 'Refusing to discard photos of reviews and chats';
            END IF;
        END $$
    """)
    op.drop_constraint(op.f("ck_return_photos_subject"), "return_photos", type_="check")
    op.drop_constraint(op.f("ck_return_photos_sent"), "return_photos", type_="check")
    op.drop_index("ix_return_photos_thread_id", "return_photos")
    op.drop_index("ix_return_photos_review_id", "return_photos")
    op.drop_constraint(
        op.f("fk_return_photos_thread_id_message_seq_support_messages"),
        "return_photos",
        type_="foreignkey",
    )
    op.drop_column("return_photos", "message_seq")
    op.drop_column("return_photos", "thread_id")
    op.drop_column("return_photos", "review_id")
    op.create_check_constraint(
        "sent",
        "return_photos",
        "(claim_id IS NULL AND trade_in_id IS NULL AND warranty_id IS NULL) OR "
        "content IS NOT NULL",
    )
    op.create_check_constraint(
        "subject",
        "return_photos",
        "(claim_id IS NULL OR order_id IS NOT NULL) AND "
        "(order_id IS NULL OR trade_in_id IS NULL) AND "
        "(warranty_id IS NULL OR (order_id IS NOT NULL AND claim_id IS NULL))",
    )
