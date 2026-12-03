"""Ekspor log audit ke CSV."""

import csv
import io
import re

import pytest
from sqlalchemy import select

from app.models import AuditLog, AuditStatus
from app.services import audit_log_service
from tests.audit_rows import OLD, add, at

URL = "/api/audit-logs/export"


def read(response) -> list[list[str]]:
    assert response.status_code == 200, response.text
    assert response.text.startswith("﻿")
    return list(csv.reader(io.StringIO(response.text[1:])))


def exports(db) -> list[AuditLog]:
    return list(db.scalars(select(AuditLog).where(AuditLog.action == "AUDIT_EXPORTED")))


def test_tanpa_login_ditolak(seeded, client):
    assert client.get(URL).status_code == 401


def test_karyawan_ditolak(login, client, seeded):
    login("karyawan_user")
    assert client.get(URL).status_code == 403
    assert exports(seeded) == []


def test_isi_csv(auditor, logs):
    response = auditor.get(URL, params={**OLD, "order": "asc"})
    assert response.headers["content-type"] == "text/csv; charset=utf-8"
    assert re.fullmatch(
        r'attachment; filename="audit-log-\d{8}-\d{6}\.csv"',
        response.headers["content-disposition"],
    )
    assert response.headers["cache-control"] == "no-store"
    rows = read(response)
    assert rows[0] == [
        "ID",
        "Waktu (UTC)",
        "Nama",
        "Username",
        "Aksi",
        "Detail",
        "Dokumen",
        "IP Address",
        "Status",
    ]
    assert rows[1] == [
        str(logs[0].log_id),
        "2020-01-01 09:00:00",
        "Ahmad Rizki",
        "karyawan_user",
        "QUERY",
        "Cara mengajukan cuti?",
        "Panduan.pdf",
        "10.0.0.1",
        "Berhasil",
    ]
    assert rows[2][2:4] == ["", "hantu"]
    assert [row[0] for row in rows[1:]] == [str(log.log_id) for log in logs]
    assert "\r\n" in response.text


def test_filter_dan_urutan_sama_dengan_daftar(auditor, logs):
    params = {**OLD, "status": "Gagal", "sort": "user", "order": "asc"}
    listed = [
        item["logId"] for item in auditor.get("/api/audit-logs", params=params).json()["items"]
    ]
    rows = read(auditor.get(URL, params=params))
    assert [int(row[0]) for row in rows[1:]] == listed == [logs[3].log_id, logs[1].log_id]


def test_ekspor_tercatat(auditor, logs, seeded):
    read(auditor.get(URL, params={**OLD, "status": "Gagal", "search": "salah"}))
    (log,) = exports(seeded)
    assert log.username_snapshot == "auditor_int"
    assert log.ip_address == "testclient"
    assert log.status == AuditStatus.BERHASIL
    assert log.detail == ("Ekspor 1 log (search=salah, status=Gagal, to=2021-01-01T00:00:00+00:00)")


def test_ekspor_tanpa_filter_tercatat(login, client, logs, seeded):
    login("super_admin")
    rows = read(client.get(URL))
    (log,) = exports(seeded)
    assert log.detail == f"Ekspor {len(rows) - 1} log (tanpa filter)"
    assert log.log_id not in {int(row[0]) for row in rows[1:]}


@pytest.mark.parametrize(
    "value",
    ['=HYPERLINK("http://x")', "+1+1", "-2", "@SUM(A1)", "\tisi", "\risi"],
)
def test_rumus_dinetralkan(auditor, seeded, value):
    add(seeded, "LOGIN_ATTEMPT", AuditStatus.GAGAL, at(5), username=value[:100], detail=value)
    rows = read(auditor.get(URL, params=OLD))
    (row,) = rows[1:]
    assert row[3] == "'" + value
    assert row[5] == "'" + value


def test_koma_kutip_dan_baris_baru_tetap_utuh(auditor, seeded):
    detail = 'Kata "kutip", koma\nbaris dua'
    add(
        seeded,
        "QUERY",
        AuditStatus.WARNING,
        at(5),
        username="lia_umum",
        detail=detail,
        documents=["a, b.pdf", "c.pdf"],
    )
    (row,) = read(auditor.get(URL, params=OLD))[1:]
    assert row[5] == detail
    assert row[6] == "a, b.pdf; c.pdf"
    assert row[8] == "Warning"


def test_terlalu_banyak_ditolak(auditor, logs, seeded, monkeypatch):
    monkeypatch.setattr(audit_log_service, "MAX_EXPORT_ROWS", 4)
    response = auditor.get(URL, params=OLD)
    assert response.status_code == 422
    assert response.json() == {
        "message": "Hasil berisi 5 log, maksimal 4. Persempit rentang waktu.",
        "fields": ["from"],
    }
    assert exports(seeded) == []
    assert read(auditor.get(URL, params={**OLD, "status": "Berhasil"}))


def test_rentang_tidak_valid(auditor, seeded):
    response = auditor.get(
        URL, params={"from": "2020-01-03T00:00:00Z", "to": "2020-01-02T00:00:00Z"}
    )
    assert response.status_code == 422
    assert exports(seeded) == []
