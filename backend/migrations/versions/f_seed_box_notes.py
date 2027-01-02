"""Fill missing maker notes on the existing catalogue bikes."""

from pathlib import Path

from alembic import op
from sqlalchemy.dialects.postgresql.psycopg import PGDialect_psycopg
from sqlalchemy.orm import Session

from tori.real_catalogue import box_note_updates, fill_box_notes, read_box_notes

revision = "f_seed_box_notes"
down_revision = "f_pre_owned_bikes"
branch_labels = None
depends_on = None


def upgrade() -> None:
    path = Path(__file__).resolve().parents[2] / "data" / "box-notes-2026-12-29.json"
    notes = read_box_notes(path)
    context = op.get_context()
    if context.as_sql:
        dialect = PGDialect_psycopg(paramstyle="named")  # type: ignore[no-untyped-call]
        for statement in box_note_updates(notes):
            sql = statement.compile(
                dialect=dialect, compile_kwargs={"literal_binds": True}
            )
            context.impl.static_output(f"{sql};")
        return
    with Session(bind=op.get_bind()) as db, db.begin():
        fill_box_notes(db, notes)


def downgrade() -> None:
    pass
