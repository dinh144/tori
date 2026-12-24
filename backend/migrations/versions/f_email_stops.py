"""Store "." where an account address holds an ideographic full stop."""

from alembic import op

revision = "f_email_stops"
down_revision = "f_session_proof"
branch_labels = None
depends_on = None

# U+3002, U+FF0E and U+FF61 in the domain of an address with one "@".
stored = r"email ~ U&'^[^@]+@[^@]*[\3002\FF0E\FF61][^@]*$'"
dotted = r"""split_part(email, '@', 1) || '@'
    || translate(split_part(email, '@', 2), U&'\3002\FF0E\FF61', '...')"""


def upgrade() -> None:
    # Sign-in looks accounts up with "." only. Where another account already has the
    # new spelling, the row stays as it is: accounts are never merged. Of two old
    # spellings of one address, the oldest account gets it.
    op.execute(f"""
        DO $$
        DECLARE account record;
        BEGIN
            FOR account IN
                SELECT id, {dotted} AS address FROM users
                WHERE {stored} ORDER BY created_at, id FOR UPDATE
            LOOP
                BEGIN
                    UPDATE users SET email = account.address WHERE id = account.id;
                EXCEPTION WHEN unique_violation THEN
                    NULL;
                END;
            END LOOP;
        END $$
    """)
    # Mailed links still work: a reset compares the two addresses, so a proof keeps
    # the old spelling only while its account does.
    op.execute(f"""
        UPDATE mail_proofs SET email = {dotted}
        WHERE {stored} AND NOT EXISTS (
            SELECT FROM users WHERE lower(users.email) = lower(mail_proofs.email)
        )
    """)


def downgrade() -> None:
    # Nothing to undo: the older release accepts "." too, and which rows had another
    # stop is not recorded.
    pass
