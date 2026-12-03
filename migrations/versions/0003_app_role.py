"""role aplikasi dengan hak terbatas

Revision ID: 0003
Revises: 0002
"""

from alembic import op

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None

UPGRADE = [
    """
    DO $$
    BEGIN
        IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'scca_app') THEN
            CREATE ROLE scca_app NOLOGIN;
        END IF;
    END $$
    """,
    "GRANT USAGE ON SCHEMA public TO scca_app",
    "GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO scca_app",
    "GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO scca_app",
    "REVOKE ALL ON alembic_version FROM scca_app",
    "REVOKE UPDATE, DELETE ON audit_logs FROM scca_app",
    "ALTER DEFAULT PRIVILEGES IN SCHEMA public"
    " GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO scca_app",
    "ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT USAGE, SELECT ON SEQUENCES TO scca_app",
]

DOWNGRADE = [
    "ALTER DEFAULT PRIVILEGES IN SCHEMA public REVOKE USAGE, SELECT ON SEQUENCES FROM scca_app",
    "ALTER DEFAULT PRIVILEGES IN SCHEMA public"
    " REVOKE SELECT, INSERT, UPDATE, DELETE ON TABLES FROM scca_app",
    "REVOKE ALL ON ALL SEQUENCES IN SCHEMA public FROM scca_app",
    "REVOKE ALL ON ALL TABLES IN SCHEMA public FROM scca_app",
    "REVOKE USAGE ON SCHEMA public FROM scca_app",
]


def upgrade() -> None:
    for statement in UPGRADE:
        op.execute(statement)


def downgrade() -> None:
    for statement in DOWNGRADE:
        op.execute(statement)
