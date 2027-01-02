"""Fill missing maker notes on the existing catalogue bikes."""

from pathlib import Path

from alembic import op
from sqlalchemy.orm import Session

from tori.real_catalogue import fill_box_notes, read_box_notes

revision = "f_seed_box_notes"
down_revision = "f_pre_owned_bikes"
branch_labels = None
depends_on = None


def upgrade() -> None:
    path = Path(__file__).resolve().parents[2] / "data" / "box-notes-2026-12-29.json"
    with Session(bind=op.get_bind()) as db, db.begin():
        fill_box_notes(db, read_box_notes(path))


def downgrade() -> None:
    pass
