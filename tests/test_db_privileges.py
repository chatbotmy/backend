"""Aplikasi memakai role scca_app yang tidak dapat mengubah atau menghapus log audit."""

import pytest
from psycopg import errors
from sqlalchemy import create_engine, select, text
from sqlalchemy.exc import DBAPIError

from app import db_roles
from app.models import AuditLog, AuditStatus, User


def add_log(db):
    user = db.scalars(select(User).where(User.username == "karyawan_user")).one()
    db.add(AuditLog(user_id=user.user_id, action="X", status=AuditStatus.GAGAL))
    db.flush()


def denied(db, statement, error=errors.InsufficientPrivilege):
    with pytest.raises(DBAPIError) as caught, db.begin_nested():
        db.execute(text(statement))
    assert isinstance(caught.value.orig, error), caught.value.orig


def test_tersambung_sebagai_role_aplikasi(seeded):
    assert seeded.scalar(text("SELECT current_user")) == "scca_app_test"
    assert seeded.scalar(text("SELECT pg_has_role('scca_app', 'USAGE')"))
    assert not seeded.scalar(text("SELECT rolsuper FROM pg_roles WHERE rolname = current_user"))


def test_menambah_log_boleh(seeded):
    add_log(seeded)
    assert seeded.scalar(select(AuditLog.action).where(AuditLog.action == "X")) == "X"


@pytest.mark.parametrize(
    "statement",
    [
        "UPDATE audit_logs SET detail = 'diubah'",
        "UPDATE audit_logs SET user_id = NULL",
        "DELETE FROM audit_logs",
        "TRUNCATE audit_logs",
        "SELECT * FROM alembic_version",
        "UPDATE alembic_version SET version_num = 'x'",
        "CREATE TABLE public.selundupan (id int)",
        "TRUNCATE users CASCADE",
    ],
)
def test_ditolak_oleh_hak_akses(seeded, statement):
    add_log(seeded)
    denied(seeded, statement)


@pytest.mark.parametrize(
    "statement",
    [
        "ALTER TABLE audit_logs DISABLE TRIGGER trg_audit_logs_row",
        "DROP TRIGGER trg_audit_logs_row ON audit_logs",
        "DROP FUNCTION audit_logs_append_only() CASCADE",
        "DROP TABLE audit_logs",
        "ALTER ROLE scca_app_test SUPERUSER",
        "SET session_replication_role = replica",
    ],
)
def test_tidak_bisa_melewati_trigger(seeded, statement):
    denied(seeded, statement, (errors.InsufficientPrivilege, errors.WrongObjectType))


def test_tidak_bisa_memberi_hak_sendiri(seeded):
    seeded.execute(text("GRANT UPDATE, DELETE ON audit_logs TO scca_app"))
    assert not seeded.scalar(text("SELECT has_table_privilege('audit_logs', 'UPDATE')"))
    assert not seeded.scalar(text("SELECT has_table_privilege('audit_logs', 'DELETE')"))


def test_tabel_baru_ikut_diberi_hak(owner_db, app_engine):
    owner_db.execute(text("CREATE TABLE uji_hak (id int)"))
    granted = owner_db.scalar(
        text("SELECT has_table_privilege('scca_app', 'uji_hak', 'SELECT, INSERT, UPDATE, DELETE')")
    )
    assert granted
    assert not owner_db.scalar(
        text("SELECT has_table_privilege('scca_app', 'uji_hak', 'TRUNCATE')")
    )


def test_hak_audit_hanya_baca_dan_tambah(owner_db):
    privileges = {
        name: owner_db.scalar(
            text("SELECT has_table_privilege('scca_app', 'audit_logs', :name)"), {"name": name}
        )
        for name in ["SELECT", "INSERT", "UPDATE", "DELETE", "TRUNCATE", "TRIGGER", "REFERENCES"]
    }
    assert privileges == {
        "SELECT": True,
        "INSERT": True,
        "UPDATE": False,
        "DELETE": False,
        "TRUNCATE": False,
        "TRIGGER": False,
        "REFERENCES": False,
    }


def test_role_login_dibuat_dan_diperbarui(engine, database_url):
    name = "scca_uji_login"
    try:
        db_roles.ensure_login_role(engine, name, "SandiPertama1")
        db_roles.ensure_login_role(engine, name, "SandiKedua2")
        with engine.connect() as connection:
            row = connection.execute(
                text(
                    "SELECT rolcanlogin, rolsuper, rolcreatedb, rolcreaterole, rolinherit,"
                    " pg_has_role(:name, 'scca_app', 'USAGE') FROM pg_roles WHERE rolname = :name"
                ),
                {"name": name},
            ).one()
        assert tuple(row) == (True, False, False, False, True, True)
        old = create_engine(database_url.set(username=name, password="SandiPertama1"))  # noqa: S106
        with pytest.raises(DBAPIError):
            old.connect()
        old.dispose()
        new = create_engine(database_url.set(username=name, password="SandiKedua2"))  # noqa: S106
        with new.connect() as connection:
            assert connection.scalar(text("SELECT count(*) FROM users")) == 0
        new.dispose()
    finally:
        with engine.begin() as connection:
            connection.exec_driver_sql(f"DROP ROLE IF EXISTS {name}")


def test_role_login_tidak_boleh_pemilik(engine):
    owner = engine.url.username
    with pytest.raises(SystemExit, match="pemilik"):
        db_roles.ensure_login_role(engine, owner, "SandiApaSaja1")
