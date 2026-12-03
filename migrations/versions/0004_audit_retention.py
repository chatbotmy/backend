"""retensi audit

Revision ID: 0004
Revises: 0003
"""

from alembic import op

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None

GUARD_WITH_PURGE = """
    CREATE OR REPLACE FUNCTION audit_logs_append_only() RETURNS trigger LANGUAGE plpgsql AS $$
    DECLARE
        purge_before text := current_setting('scca.audit_purge_before', true);
    BEGIN
        IF TG_OP = 'UPDATE' AND pg_trigger_depth() > 1 AND NEW.user_id IS NULL
           AND to_jsonb(NEW) - 'user_id' = to_jsonb(OLD) - 'user_id' THEN
            RETURN NEW;
        END IF;
        IF TG_OP = 'DELETE' AND coalesce(purge_before, '') <> ''
           AND OLD.created_at < purge_before::timestamptz
           AND OLD.created_at < now() - interval '30 days' THEN
            RETURN OLD;
        END IF;
        RAISE EXCEPTION 'audit_logs hanya boleh ditambah';
    END $$
"""

GUARD_ORIGINAL = """
    CREATE OR REPLACE FUNCTION audit_logs_append_only() RETURNS trigger LANGUAGE plpgsql AS $$
    BEGIN
        IF TG_OP = 'UPDATE' AND pg_trigger_depth() > 1 AND NEW.user_id IS NULL
           AND to_jsonb(NEW) - 'user_id' = to_jsonb(OLD) - 'user_id' THEN
            RETURN NEW;
        END IF;
        RAISE EXCEPTION 'audit_logs hanya boleh ditambah';
    END $$
"""

PURGE = """
    CREATE FUNCTION purge_audit_logs(keep_days integer) RETURNS bigint LANGUAGE plpgsql AS $$
    DECLARE
        cutoff timestamptz;
        removed bigint;
    BEGIN
        IF keep_days IS NULL OR keep_days < 30 THEN
            RAISE EXCEPTION 'Retensi audit minimal 30 hari';
        END IF;
        cutoff := now() - make_interval(days => keep_days);
        PERFORM set_config('scca.audit_purge_before', cutoff::text, true);
        DELETE FROM audit_logs WHERE created_at < cutoff;
        GET DIAGNOSTICS removed = ROW_COUNT;
        PERFORM set_config('scca.audit_purge_before', '', true);
        INSERT INTO audit_logs (username_snapshot, action, detail, status)
        VALUES (
            'sistem',
            'AUDIT_PURGED',
            format('%s log sebelum %s dihapus (retensi %s hari)', removed, cutoff, keep_days),
            'BERHASIL'
        );
        RETURN removed;
    END $$
"""


def upgrade() -> None:
    op.execute(GUARD_WITH_PURGE)
    op.execute(PURGE)
    op.execute("REVOKE EXECUTE ON FUNCTION purge_audit_logs(integer) FROM PUBLIC")


def downgrade() -> None:
    op.execute("DROP FUNCTION purge_audit_logs(integer)")
    op.execute(GUARD_ORIGINAL)
