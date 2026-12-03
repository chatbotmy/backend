"""Dasbor kesehatan sistem untuk administrator dan auditor."""

import uuid
from datetime import timedelta

import pytest
from sqlalchemy import func, select, update

from app.core.config import get_settings
from app.models import (
    AuditLog,
    AuditStatus,
    ChatHistory,
    ChatMessage,
    Document,
    DocumentChunk,
    FeedbackRating,
    IndexStatus,
    User,
    UserSession,
)
from tests.audit_rows import add

URL = "/api/metrics"


def ago(**delta):
    return func.now() - timedelta(**delta)


def user_id(db, username):
    return db.scalar(select(User.user_id).where(User.username == username))


def metrics(client) -> dict:
    response = client.get(URL)
    assert response.status_code == 200, response.text
    return response.json()


def add_session(db, username, expires, revoked=None):
    db.add(
        UserSession(
            session_id=uuid.uuid4(),
            user_id=user_id(db, username),
            token_hash=uuid.uuid4().hex,
            expires_at=expires,
            revoked_at=revoked,
        )
    )
    db.flush()


def add_document(db, status=IndexStatus.INDEXED, models=()):
    document = Document(
        file_name="a.pdf",
        file_type="PDF",
        file_size_bytes=1,
        storage_path="x",
        index_status=status,
        chunks=[
            DocumentChunk(chunk_index=index, chunk_text="isi", embedding_model=model)
            for index, model in enumerate(models)
        ],
    )
    db.add(document)
    db.flush()


def add_messages(db, *rows):
    db.add(
        ChatHistory(
            user_id=user_id(db, "karyawan_user"),
            messages=[ChatMessage(question_text="q", **row) for row in rows],
        )
    )
    db.flush()


def test_tanpa_login_ditolak(seeded, client):
    assert client.get(URL).status_code == 401


@pytest.mark.parametrize("username", ["karyawan_user", "lia_umum"])
def test_karyawan_ditolak_dan_tercatat(login, client, seeded, username):
    login(username)
    assert client.get(URL).status_code == 403
    (log,) = seeded.scalars(select(AuditLog).where(AuditLog.action == "ACCESS_DENIED"))
    assert log.username_snapshot == username


@pytest.mark.parametrize("username", ["auditor_int", "super_admin"])
def test_sistem_kosong(login, client, seeded, username):
    login(username)
    body = metrics(client)
    assert body.pop("generatedAt")
    assert body.pop("database")["status"] == "Online"
    assert body == {
        "activeUsers": 1,
        "vectorDb": {
            "status": "Empty",
            "embeddingModel": get_settings().embedding_model,
            "chunks": 0,
            "staleChunks": 0,
        },
        "llm": {
            "status": "Running",
            "model": get_settings().llm_model,
            "recentQueries": 0,
            "recentFailures": 0,
        },
        "responseTime": {"averageMs": None, "p95Ms": None, "samples": 0},
        "documents": {"total": 0, "indexed": 0, "pending": 0, "indexing": 0, "failed": 0},
        "last24h": {
            "questions": 0,
            "answered": 0,
            "notFound": 0,
            "failed": 0,
            "likes": 0,
            "dislikes": 0,
            "accessDenied": 0,
            "failedLogins": 0,
        },
    }


def test_latensi_database(auditor):
    assert metrics(auditor)["database"]["latencyMs"] >= 0


def test_pengguna_aktif(auditor, seeded):
    add_session(seeded, "karyawan_user", ago(minutes=-30))
    add_session(seeded, "karyawan_user", ago(minutes=-60))
    add_session(seeded, "lia_umum", ago(seconds=1))
    add_session(seeded, "maya_hr", ago(minutes=-30), revoked=ago(minutes=1))
    add_session(seeded, "eko_it", ago(minutes=-30))
    add_session(seeded, "bagus_legal", ago(minutes=-30))
    seeded.execute(update(User).where(User.username == "eko_it").values(is_active=False))
    seeded.execute(update(User).where(User.username == "bagus_legal").values(deleted_at=func.now()))
    assert metrics(auditor)["activeUsers"] == 2


def test_sesi_logout_tidak_dihitung(login, client, seeded):
    login("karyawan_user")
    client.post("/api/logout")
    login("auditor_int")
    assert metrics(client)["activeUsers"] == 1


MODEL = get_settings().embedding_model


@pytest.mark.parametrize(
    ("documents", "status", "chunks", "stale"),
    [
        ([(IndexStatus.INDEXED, [MODEL, MODEL])], "Healthy", 2, 0),
        ([(IndexStatus.INDEXED, [MODEL]), (IndexStatus.PENDING, [])], "Healthy", 1, 0),
        ([(IndexStatus.INDEXED, [MODEL, "lama/model"])], "Degraded", 1, 1),
        ([(IndexStatus.INDEXED, [MODEL, None])], "Degraded", 1, 1),
        ([(IndexStatus.INDEXED, [MODEL]), (IndexStatus.FAILED, [])], "Degraded", 1, 0),
        ([(IndexStatus.INDEXED, ["lama/model"])], "Empty", 0, 1),
    ],
)
def test_status_vektor(auditor, seeded, documents, status, chunks, stale):
    for index_status, models in documents:
        add_document(seeded, index_status, models)
    vector = metrics(auditor)["vectorDb"]
    assert (vector["status"], vector["chunks"], vector["staleChunks"]) == (status, chunks, stale)


def test_jumlah_dokumen(auditor, seeded):
    for status, count in [
        (IndexStatus.INDEXED, 3),
        (IndexStatus.PENDING, 2),
        (IndexStatus.INDEXING, 1),
        (IndexStatus.FAILED, 1),
    ]:
        for _ in range(count):
            add_document(seeded, status)
    assert metrics(auditor)["documents"] == {
        "total": 7,
        "indexed": 3,
        "pending": 2,
        "indexing": 1,
        "failed": 1,
    }


def queries(db, *statuses, minutes=1):
    for offset, status in enumerate(statuses):
        add(db, "QUERY", status, ago(minutes=minutes, seconds=offset), username="karyawan_user")


OK, FAIL, WARN = AuditStatus.BERHASIL, AuditStatus.GAGAL, AuditStatus.WARNING


@pytest.mark.parametrize(
    ("statuses", "status", "failures"),
    [
        ([OK, WARN, OK], "Running", 0),
        ([OK, OK, WARN, FAIL], "Degraded", 1),
        ([OK, FAIL, OK, FAIL], "Error", 2),
        ([FAIL], "Error", 1),
    ],
)
def test_status_llm(auditor, seeded, statuses, status, failures):
    queries(seeded, *statuses)
    llm = metrics(auditor)["llm"]
    assert llm["status"] == status
    assert llm["recentQueries"] == len(statuses)
    assert llm["recentFailures"] == failures


def test_kegagalan_lama_diabaikan(auditor, seeded):
    queries(seeded, FAIL, FAIL, minutes=61)
    queries(seeded, OK)
    llm = metrics(auditor)["llm"]
    assert (llm["status"], llm["recentQueries"]) == ("Running", 1)


def test_hanya_dua_puluh_kueri_terakhir(auditor, seeded):
    queries(seeded, FAIL, minutes=30)
    queries(seeded, *[OK] * 20, minutes=10)
    llm = metrics(auditor)["llm"]
    assert (llm["status"], llm["recentQueries"], llm["recentFailures"]) == ("Running", 20, 0)


def test_dua_puluh_satu_kueri_menghitung_yang_terbaru(auditor, seeded):
    queries(seeded, *[OK] * 20, minutes=30)
    queries(seeded, FAIL, minutes=10)
    llm = metrics(auditor)["llm"]
    assert (llm["status"], llm["recentQueries"], llm["recentFailures"]) == ("Degraded", 20, 1)


def test_llm_tanpa_kunci(auditor, monkeypatch):
    monkeypatch.setattr(get_settings(), "llm_api_key", None)
    assert metrics(auditor)["llm"]["status"] == "Not configured"


def test_waktu_respons(auditor, seeded):
    add_messages(
        seeded,
        *[{"response_time_ms": value * 100, "answer_text": "a"} for value in range(1, 21)],
        {"response_time_ms": None},
        {"response_time_ms": 99_000, "answer_text": "a", "created_at": ago(hours=25)},
    )
    assert metrics(auditor)["responseTime"] == {"averageMs": 1050, "p95Ms": 1905, "samples": 20}


def test_aktivitas_24_jam(auditor, seeded):
    for status in [OK, OK, WARN, FAIL]:
        add(seeded, "QUERY", status, ago(hours=1), username="karyawan_user")
    add(seeded, "QUERY", OK, ago(hours=25), username="karyawan_user")
    add(seeded, "ACCESS_DENIED", FAIL, ago(hours=2), username="karyawan_user")
    add(seeded, "ACCESS_DENIED", FAIL, ago(hours=30), username="karyawan_user")
    add(seeded, "LOGIN_ATTEMPT", FAIL, ago(hours=3), username="hantu")
    add(seeded, "LOGIN_ATTEMPT", FAIL, ago(hours=3), username="hantu")
    add(seeded, "LOGIN_ATTEMPT", FAIL, ago(hours=48), username="hantu")
    like, dislike = FeedbackRating.LIKE, FeedbackRating.DISLIKE
    add_messages(
        seeded,
        {"answer_text": "a", "feedback_rating": like, "feedback_timestamp": ago(hours=1)},
        {"answer_text": "a", "feedback_rating": like, "feedback_timestamp": ago(hours=2)},
        {"answer_text": "a", "feedback_rating": dislike, "feedback_timestamp": ago(hours=3)},
        {"answer_text": "a", "feedback_rating": dislike, "feedback_timestamp": ago(hours=25)},
    )
    assert metrics(auditor)["last24h"] == {
        "questions": 4,
        "answered": 2,
        "notFound": 1,
        "failed": 1,
        "likes": 2,
        "dislikes": 1,
        "accessDenied": 1,
        "failedLogins": 2,
    }
