"""Menghapus log audit yang melewati masa retensi (NFR-SEC-009).

Jalankan berkala dengan kredensial pemilik database: `python -m app.audit_retention`.
Database menolak retensi di bawah 30 hari, apa pun isi konfigurasinya.
"""

from sqlalchemy import Connection, create_engine, text

from app.core.config import get_settings


def purge(connection: Connection, keep_days: int) -> int:
    return connection.scalar(text("SELECT purge_audit_logs(:days)"), {"days": keep_days})


def main() -> None:
    settings = get_settings()
    engine = create_engine(settings.owner_database_url)
    try:
        with engine.begin() as connection:
            removed = purge(connection, settings.audit_retention_days)
    finally:
        engine.dispose()
    print(f"{removed} log audit dihapus (retensi {settings.audit_retention_days} hari).")  # noqa: T201


if __name__ == "__main__":
    main()
