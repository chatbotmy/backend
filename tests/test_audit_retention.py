"""Retensi log audit: hanya fungsi purge yang boleh menghapus, minimal 30 hari."""

from datetime import timedelta

import pytest
from psycopg import errors
from pydantic import ValidationError
from sqlalchemy import func, select, text
from sqlalchemy.exc import DBAPIError

from app.audit_retention import purge
from app.core.config import Settings
from app.models import AuditLog, AuditStatus
from tests.audit_rows import add
from tests.test_config import BASE


def aged(db, days: float) -> int:
    return add(db, "QUERY", AuditStatus.BERHASIL, func.now() - timedelta(days=days)).log_id


def remaining(db) -> set[int]:
    return set(db.scalars(select(AuditLog.log_id).where(AuditLog.action == "QUERY")))


@pytest.fixture
def rows(owner_db):
    return {days: aged(owner_db, days) for days in [0, 29, 30.5, 31, 400]}


def test_hapus_yang_melewati_retensi(owner_db, rows):
    assert purge(owner_db.connection(), 30) == 3
    assert remaining(owner_db) == {rows[0], rows[29]}


def test_retensi_panjang(owner_db, rows):
    assert purge(owner_db.connection(), 365) == 1
    assert remaining(owner_db) == {rows[0], rows[29], rows[30.5], rows[31]}


def test_purge_tercatat(owner_db, rows):
    purge(owner_db.connection(), 365)
    (log,) = owner_db.scalars(select(AuditLog).where(AuditLog.action == "AUDIT_PURGED"))
    assert log.username_snapshot == "sistem"
    assert log.user_id is None
    assert log.status == AuditStatus.BERHASIL
    assert log.detail.startswith("1 log sebelum ")
    assert log.detail.endswith(" dihapus (retensi 365 hari)")


def test_purge_tanpa_log_lama_tetap_tercatat(owner_db):
    aged(owner_db, 1)
    assert purge(owner_db.connection(), 30) == 0
    assert owner_db.scalar(select(func.count()).where(AuditLog.action == "AUDIT_PURGED")) == 1


@pytest.mark.parametrize("days", [29, 0, -1, None])
def test_retensi_di_bawah_minimum_ditolak(owner_db, rows, days):
    with pytest.raises(DBAPIError, match="minimal 30 hari"), owner_db.begin_nested():
        purge(owner_db.connection(), days)
    assert len(remaining(owner_db)) == 5


def delete_with_marker(db, log_id, marker):
    db.execute(
        text("SELECT set_config('scca.audit_purge_before', :value, true)"), {"value": marker}
    )
    db.execute(text("DELETE FROM audit_logs WHERE log_id = :id"), {"id": log_id})


@pytest.mark.parametrize(
    ("days", "marker"),
    [
        (400, ""),
        (10, "2999-01-01 00:00:00+00"),
        (29, "2999-01-01 00:00:00+00"),
        (400, "1990-01-01 00:00:00+00"),
    ],
)
def test_hapus_langsung_tetap_ditolak(owner_db, days, marker):
    log_id = aged(owner_db, days)
    with pytest.raises(DBAPIError, match="hanya boleh ditambah"), owner_db.begin_nested():
        delete_with_marker(owner_db, log_id, marker)
    assert log_id in remaining(owner_db)


def test_penanda_hanya_berlaku_untuk_log_tua(owner_db):
    log_id = aged(owner_db, 400)
    delete_with_marker(owner_db, log_id, "2999-01-01 00:00:00+00")
    assert log_id not in remaining(owner_db)


def test_penanda_dibersihkan_setelah_purge(owner_db, rows):
    purge(owner_db.connection(), 30)
    assert owner_db.scalar(text("SELECT current_setting('scca.audit_purge_before', true)")) == ""


def test_role_aplikasi_tidak_bisa_purge(seeded):
    with pytest.raises(DBAPIError) as caught, seeded.begin_nested():
        purge(seeded.connection(), 365)
    assert isinstance(caught.value.orig, errors.InsufficientPrivilege)


def test_role_aplikasi_tidak_bisa_hapus_walau_ada_penanda(seeded):
    log_id = aged(seeded, 400)
    with pytest.raises(DBAPIError) as caught, seeded.begin_nested():
        delete_with_marker(seeded, log_id, "2999-01-01 00:00:00+00")
    assert isinstance(caught.value.orig, errors.InsufficientPrivilege)


@pytest.mark.parametrize("days", [29, 0])
def test_konfigurasi_retensi_minimum(days):
    with pytest.raises(ValidationError, match="greater than or equal to 30"):
        Settings(**BASE, audit_retention_days=days)
