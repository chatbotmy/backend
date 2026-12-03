"""Membuat atau memperbarui role login aplikasi dari APP_DB_USER dan APP_DB_PASSWORD.

Jalankan sekali setelah `alembic upgrade head`: `python -m app.db_roles`.
"""

from psycopg import sql
from sqlalchemy import Engine, create_engine

from app.core.config import get_settings

APP_ROLE = "scca_app"


def ensure_login_role(owner: Engine, username: str, password: str) -> None:
    """Role login hanya mewarisi hak role scca_app yang dibuat migrasi 0003."""
    name = sql.Identifier(username)
    with owner.begin() as connection:
        cursor = connection.connection.driver_connection.cursor()
        cursor.execute("SELECT EXISTS (SELECT FROM pg_roles WHERE rolname = %s)", (APP_ROLE,))
        if not cursor.fetchone()[0]:
            raise SystemExit("Role scca_app belum ada. Jalankan `alembic upgrade head` dulu.")
        cursor.execute("SELECT current_user = %s", (username,))
        if cursor.fetchone()[0]:
            raise SystemExit("Role aplikasi tidak boleh sama dengan pemilik database.")
        cursor.execute("SELECT EXISTS (SELECT FROM pg_roles WHERE rolname = %s)", (username,))
        verb = "ALTER" if cursor.fetchone()[0] else "CREATE"
        cursor.execute(
            sql.SQL(
                "{} ROLE {} LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE INHERIT NOBYPASSRLS"
                " PASSWORD {}"
            ).format(sql.SQL(verb), name, sql.Literal(password))
        )
        cursor.execute(sql.SQL("GRANT {} TO {}").format(sql.Identifier(APP_ROLE), name))


def main() -> None:
    settings = get_settings()
    if settings.app_db_user is None or settings.app_db_password is None:
        raise SystemExit("Isi APP_DB_USER dan APP_DB_PASSWORD di .env terlebih dahulu.")
    owner = create_engine(settings.owner_database_url)
    try:
        ensure_login_role(owner, settings.app_db_user, settings.app_db_password.get_secret_value())
    finally:
        owner.dispose()
    print(f"Role {settings.app_db_user} siap dipakai aplikasi.")  # noqa: T201


if __name__ == "__main__":
    main()
