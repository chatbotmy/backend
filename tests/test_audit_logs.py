"""Tinjau log audit oleh auditor dan administrator."""

from datetime import UTC, datetime

import pytest
from sqlalchemy import select

from app.models import AuditLog, AuditStatus, User

URL = "/api/audit-logs"
OLD = {"to": "2021-01-01T00:00:00Z"}


def at(day: int, hour: int = 9) -> datetime:
    return datetime(2020, 1, day, hour, tzinfo=UTC)


def add(db, action, status, when, *, username=None, detail=None, ip=None, documents=None):
    user = db.scalar(select(User).where(User.username == username)) if username else None
    log = AuditLog(
        user_id=user.user_id if user else None,
        username_snapshot=username,
        action=action,
        detail=detail,
        documents=documents,
        ip_address=ip,
        status=status,
        created_at=when,
    )
    db.add(log)
    db.flush()
    return log


@pytest.fixture
def logs(seeded):
    rows = [
        add(
            seeded,
            "QUERY",
            AuditStatus.BERHASIL,
            at(1),
            username="karyawan_user",
            detail="Cara mengajukan cuti?",
            ip="10.0.0.1",
            documents=["Panduan.pdf"],
        ),
        add(
            seeded,
            "LOGIN_ATTEMPT",
            AuditStatus.GAGAL,
            at(2),
            username="hantu",
            detail="Username atau password salah",
            ip="10.0.0.9",
        ),
        add(
            seeded,
            "QUERY",
            AuditStatus.WARNING,
            at(3),
            username="lia_umum",
            detail="Diskon 50% untuk_semua",
            ip="10.0.0.2",
        ),
        add(
            seeded,
            "ACCESS_DENIED",
            AuditStatus.GAGAL,
            at(4),
            username="karyawan_user",
            detail="GET /api/admin/users",
            ip="10.0.0.1",
        ),
        add(
            seeded,
            "QUERY",
            AuditStatus.BERHASIL,
            at(4),
            username="maya_hr",
            detail="Jadwal gajian",
            ip="10.0.0.3",
        ),
    ]
    return rows


@pytest.fixture
def auditor(login, client):
    login("auditor_int")
    return client


def ids(response):
    assert response.status_code == 200, response.text
    return [item["logId"] for item in response.json()["items"]]


def test_tanpa_login_ditolak(seeded, client):
    assert client.get(URL).status_code == 401


@pytest.mark.parametrize("username", ["karyawan_user", "alex_ceo"])
def test_karyawan_ditolak_dan_tercatat(login, client, seeded, username):
    login(username)
    assert client.get(URL).status_code == 403
    (log,) = seeded.scalars(select(AuditLog).where(AuditLog.action == "ACCESS_DENIED"))
    assert log.username_snapshot == username
    assert log.detail == f"GET {URL}"


@pytest.mark.parametrize("username", ["auditor_int", "super_admin"])
def test_auditor_dan_admin_boleh(login, client, logs, username):
    login(username)
    assert len(ids(client.get(URL, params=OLD))) == 5


def test_isi_satu_log(auditor, logs, seeded):
    user = seeded.scalar(select(User).where(User.username == "karyawan_user"))
    body = auditor.get(URL, params={**OLD, "action": "QUERY", "search": "cuti"}).json()
    assert body["items"] == [
        {
            "logId": logs[0].log_id,
            "timestamp": "2020-01-01T09:00:00Z",
            "userId": str(user.user_id),
            "name": "Ahmad Rizki",
            "username": "karyawan_user",
            "action": "QUERY",
            "detail": "Cara mengajukan cuti?",
            "documents": ["Panduan.pdf"],
            "ipAddress": "10.0.0.1",
            "status": "Berhasil",
        }
    ]


def test_username_tak_dikenal_tanpa_nama(auditor, logs):
    (item,) = auditor.get(URL, params={**OLD, "search": "hantu"}).json()["items"]
    assert item["userId"] is None
    assert item["name"] is None
    assert item["username"] == "hantu"
    assert item["documents"] == []
    assert item["status"] == "Gagal"


def test_urutan_terbaru_dulu_lalu_id(auditor, logs):
    expected = [logs[4], logs[3], logs[2], logs[1], logs[0]]
    assert ids(auditor.get(URL, params=OLD)) == [log.log_id for log in expected]


def test_log_baru_muncul_paling_atas(auditor, logs):
    (first,) = ids(auditor.get(URL, params={"limit": 1}))
    assert first not in [log.log_id for log in logs]


def test_urut_naik(auditor, logs):
    response = auditor.get(URL, params={**OLD, "order": "asc"})
    assert ids(response) == [log.log_id for log in logs]


def test_urut_nama_pengguna(auditor, logs):
    response = auditor.get(URL, params={**OLD, "sort": "user", "order": "asc"})
    assert ids(response) == [log.log_id for log in [logs[0], logs[3], logs[1], logs[2], logs[4]]]


@pytest.mark.parametrize(
    ("sort", "expected"),
    [("action", [4, 2, 0, 1, 3]), ("status", [2, 3, 1, 4, 0])],
)
def test_urut_aksi_dan_status(auditor, logs, sort, expected):
    response = auditor.get(URL, params={**OLD, "sort": sort})
    assert ids(response) == [logs[i].log_id for i in expected]


@pytest.mark.parametrize(
    ("params", "expected"),
    [
        ({"status": "Gagal"}, [3, 1]),
        ({"status": "Warning"}, [2]),
        ({"status": "Berhasil"}, [4, 0]),
        ({"action": "QUERY"}, [4, 2, 0]),
        ({"action": "QUERY", "status": "Berhasil"}, [4, 0]),
        ({"from": "2020-01-02T09:00:00Z", "to": "2020-01-03T09:00:00Z"}, [2, 1]),
        ({"from": "2020-01-02T09:00:01Z", "to": "2020-01-03T08:59:59Z"}, []),
        ({"from": "2020-01-02T16:00:00+07:00", "to": "2020-01-03T16:00:00+07:00"}, [2, 1]),
        ({"from": "2020-01-04T09:00:00"}, [4, 3]),
        ({"search": "ahmad"}, [3, 0]),
        ({"search": "10.0.0.3"}, [4]),
        ({"search": "gajian"}, [4]),
        ({"search": "access_denied"}, [3]),
        ({"search": "50%"}, [2]),
        ({"search": "k_s"}, [2]),
        ({"search": "n_a"}, [1]),
    ],
)
def test_saring(auditor, logs, params, expected):
    response = auditor.get(URL, params={**OLD, **params})
    assert ids(response) == [logs[i].log_id for i in expected]
    assert response.json()["total"] == len(expected)


def test_saring_pengguna(auditor, logs, seeded):
    user = seeded.scalar(select(User).where(User.username == "karyawan_user"))
    response = auditor.get(URL, params={**OLD, "userId": str(user.user_id)})
    assert ids(response) == [logs[3].log_id, logs[0].log_id]


def test_halaman(auditor, logs):
    response = auditor.get(URL, params={**OLD, "limit": 2, "offset": 1})
    assert ids(response) == [logs[3].log_id, logs[2].log_id]
    assert response.json()["total"] == 5


def test_ringkasan_mengabaikan_status(auditor, logs):
    body = auditor.get(URL, params={**OLD, "status": "Gagal"}).json()
    assert body["total"] == 2
    assert body["counts"] == {"all": 5, "berhasil": 2, "gagal": 2, "warning": 1}


def test_ringkasan_mengikuti_filter_lain(auditor, logs):
    body = auditor.get(URL, params={**OLD, "action": "QUERY", "status": "Gagal"}).json()
    assert body["total"] == 0
    assert body["counts"] == {"all": 3, "berhasil": 2, "gagal": 0, "warning": 1}


def test_ringkasan_kosong(auditor, logs):
    body = auditor.get(URL, params={"to": "2019-01-01T00:00:00Z"}).json()
    assert body == {
        "items": [],
        "total": 0,
        "counts": {"all": 0, "berhasil": 0, "gagal": 0, "warning": 0},
    }


def test_waktu_awal_setelah_akhir_ditolak(auditor, logs):
    response = auditor.get(
        URL, params={"from": "2020-01-03T00:00:00Z", "to": "2020-01-02T00:00:00Z"}
    )
    assert response.status_code == 422
    assert response.json() == {
        "message": "Waktu awal harus sebelum waktu akhir.",
        "fields": ["from"],
    }


@pytest.mark.parametrize(
    "params",
    [
        {"action": "HAPUS_SEMUA"},
        {"status": "BERHASIL"},
        {"sort": "password_hash"},
        {"order": "acak"},
        {"from": "kemarin"},
        {"userId": "bukan-uuid"},
        {"limit": 0},
        {"limit": 101},
        {"offset": -1},
        {"search": "x" * 101},
    ],
)
def test_parameter_tidak_valid(auditor, params):
    assert auditor.get(URL, params=params).status_code == 422
