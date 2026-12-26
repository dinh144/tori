"""Let account deletion clear staff's words in handover and frame serial history."""

from alembic import op

revision = "f_deletion_notes"
down_revision = "f_trade_in_rules"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Everything else in both tables stays as unchangeable as before.
    op.execute("""
        CREATE OR REPLACE FUNCTION protect_handover() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            IF TG_OP = 'UPDATE' AND OLD.facts ? 'consent_reference'
                AND NEW.facts = OLD.facts || '{"consent_reference": "[deleted]"}'
                AND to_jsonb(NEW) - 'facts' = to_jsonb(OLD) - 'facts' THEN
                RETURN NEW;
            END IF;
            RAISE EXCEPTION 'Handover history is append-only';
        END;
        $$
    """)
    op.execute("""
        CREATE OR REPLACE FUNCTION keep_frame_serials() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            IF TG_OP = 'UPDATE' AND OLD.holds AND NOT NEW.holds
                AND to_jsonb(NEW) - 'holds' = to_jsonb(OLD) - 'holds' THEN
                RETURN NEW;
            END IF;
            IF TG_OP = 'UPDATE' AND OLD.reason IS NOT NULL AND NEW.reason = '[deleted]'
                AND to_jsonb(NEW) - 'reason' = to_jsonb(OLD) - 'reason' THEN
                RETURN NEW;
            END IF;
            RAISE EXCEPTION 'Frame serial history is immutable';
        END;
        $$
    """)
    # Row triggers never see a TRUNCATE.
    op.execute("""
        CREATE TRIGGER handover_no_truncate BEFORE TRUNCATE ON handover_events
            FOR EACH STATEMENT EXECUTE FUNCTION protect_handover();
        CREATE TRIGGER frame_serials_no_truncate BEFORE TRUNCATE ON frame_serials
            FOR EACH STATEMENT EXECUTE FUNCTION keep_frame_serials();
    """)
    # Accounts deleted before this kept these words; their orders carry the marker.
    op.execute("""
        UPDATE handover_events
        SET facts = facts || '{"consent_reference": "[deleted]"}'
        FROM order_units
        JOIN order_lines ON order_lines.id = order_units.line_id
        JOIN orders ON orders.id = order_lines.order_id
        WHERE order_units.id = handover_events.unit_id
            AND orders.request_digest = '[deleted]'
            AND facts ? 'consent_reference'
            AND facts ->> 'consent_reference' IS DISTINCT FROM '[deleted]'
    """)
    op.execute("""
        UPDATE frame_serials
        SET reason = '[deleted]'
        FROM order_units
        JOIN order_lines ON order_lines.id = order_units.line_id
        JOIN orders ON orders.id = order_lines.order_id
        WHERE order_units.id = frame_serials.unit_id
            AND orders.request_digest = '[deleted]'
            AND reason <> '[deleted]'
    """)


def downgrade() -> None:
    op.execute("DROP TRIGGER handover_no_truncate ON handover_events")
    op.execute("DROP TRIGGER frame_serials_no_truncate ON frame_serials")
    op.execute("""
        CREATE OR REPLACE FUNCTION protect_handover() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN RAISE EXCEPTION 'Handover history is append-only'; END $$
    """)
    op.execute("""
        CREATE OR REPLACE FUNCTION keep_frame_serials() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            IF TG_OP = 'UPDATE' AND OLD.holds AND NOT NEW.holds
                AND to_jsonb(NEW) - 'holds' = to_jsonb(OLD) - 'holds' THEN
                RETURN NEW;
            END IF;
            RAISE EXCEPTION 'Frame serial history is immutable';
        END;
        $$
    """)
