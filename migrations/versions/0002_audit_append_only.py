"""audit append only

Revision ID: 0002
Revises: 0001
"""

from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Satu-satunya UPDATE yang diizinkan adalah ON DELETE SET NULL dari foreign key
    # user_id. Aksi itu berjalan di dalam trigger, sehingga kedalamannya lebih dari 1.
    op.execute("""
        CREATE FUNCTION audit_logs_append_only() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            IF TG_OP = 'UPDATE' AND pg_trigger_depth() > 1 AND NEW.user_id IS NULL
               AND to_jsonb(NEW) - 'user_id' = to_jsonb(OLD) - 'user_id' THEN
                RETURN NEW;
            END IF;
            RAISE EXCEPTION 'audit_logs hanya boleh ditambah';
        END $$
    """)
    op.execute("""
        CREATE TRIGGER trg_audit_logs_row BEFORE UPDATE OR DELETE ON audit_logs
        FOR EACH ROW EXECUTE FUNCTION audit_logs_append_only()
    """)
    op.execute("""
        CREATE TRIGGER trg_audit_logs_truncate BEFORE TRUNCATE ON audit_logs
        FOR EACH STATEMENT EXECUTE FUNCTION audit_logs_append_only()
    """)


def downgrade() -> None:
    op.execute("DROP TRIGGER trg_audit_logs_truncate ON audit_logs")
    op.execute("DROP TRIGGER trg_audit_logs_row ON audit_logs")
    op.execute("DROP FUNCTION audit_logs_append_only()")
