from datetime import timedelta

import pytest
from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from app.models import AuditLog, AuditStatus
from app.services import login_limiter
from app.services.audit_service import AuditAction
from app.services.login_limiter import MAX_FAILURES_PER_ACCOUNT, MAX_FAILURES_PER_IP, WINDOW


def add_failures(db, count, username="karyawan_user", ip="testclient", age=timedelta(0)):
    db.add_all(
        AuditLog(
            username_snapshot=username,
            action=AuditAction.LOGIN_ATTEMPT,
            status=AuditStatus.GAGAL,
            ip_address=ip,
            created_at=func.now() - age,
        )
        for _ in range(count)
    )
    db.flush()


def count_logs(db, action):
    return db.scalar(select(func.count()).select_from(AuditLog).where(AuditLog.action == action))


def test_diblokir_setelah_batas_meski_password_benar(login):
    for _ in range(MAX_FAILURES_PER_ACCOUNT):
        assert login("karyawan_user", "Salah1234").status_code == 401
    response = login("karyawan_user")
    assert response.status_code == 429
    assert response.headers["retry-after"] == "900"


def test_satu_kegagalan_sebelum_batas_masih_boleh(login, seeded):
    add_failures(seeded, MAX_FAILURES_PER_ACCOUNT - 1)
    assert login("karyawan_user").status_code == 200


def test_variasi_huruf_dan_spasi_tidak_menghindari_batas(login, seeded):
    add_failures(seeded, MAX_FAILURES_PER_ACCOUNT)
    assert login(" KARYAWAN_user ").status_code == 429


def test_akun_lain_tidak_ikut_diblokir(login, seeded):
    add_failures(seeded, MAX_FAILURES_PER_ACCOUNT)
    assert login("super_admin").status_code == 200


def test_ip_lain_tidak_mengunci_akun(login, seeded):
    add_failures(seeded, MAX_FAILURES_PER_ACCOUNT, ip="10.0.0.9")
    assert login("karyawan_user").status_code == 200


def test_batas_per_ip_mencegah_password_spraying(login, seeded):
    for number in range(MAX_FAILURES_PER_IP):
        add_failures(seeded, 1, username=f"akun{number}")
    assert login("super_admin").status_code == 429


def test_kegagalan_lama_tidak_dihitung(login, seeded):
    add_failures(seeded, MAX_FAILURES_PER_IP, age=WINDOW + timedelta(seconds=1))
    assert login("karyawan_user").status_code == 200


def test_login_berhasil_mengulang_hitungan_akun(login, seeded):
    add_failures(seeded, MAX_FAILURES_PER_ACCOUNT - 1)
    assert login("karyawan_user").status_code == 200
    for _ in range(MAX_FAILURES_PER_ACCOUNT - 1):
        assert login("karyawan_user", "Salah1234").status_code == 401
    assert login("karyawan_user").status_code == 200


def test_peringatan_dicatat_sekali(login, seeded):
    for _ in range(MAX_FAILURES_PER_ACCOUNT + 3):
        login("karyawan_user", "Salah1234")
    assert count_logs(seeded, AuditAction.SECURITY_ALERT) == 1
    assert count_logs(seeded, AuditAction.LOGIN_ATTEMPT) == MAX_FAILURES_PER_ACCOUNT


@pytest.mark.parametrize(("username", "expected"), [("karyawan_user", 429), ("super_admin", 200)])
def test_percobaan_paralel_untuk_akun_sama_ditolak(login, engine, username, expected):
    with Session(engine) as other:
        assert login_limiter.try_lock(other, "KARYAWAN_USER", "testclient")
        assert login(username).status_code == expected
        other.execute(text("ROLLBACK"))
