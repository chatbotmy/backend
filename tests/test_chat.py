"""UC-04 Mengajukan pertanyaan, UC-05 History pertanyaan, UC-06 Beri feedback jawaban."""

import threading
import uuid
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, delete, func, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.database import get_db
from app.main import app
from app.models import (
    AuditLog,
    AuditStatus,
    ChatHistory,
    ChatMessage,
    Document,
    DocumentChunk,
    FeedbackRating,
    MessageSource,
    User,
)
from app.seed import seed
from app.services import rag_service
from app.services.rag_service import STUB_ANSWER, Answer, AnswerUnavailableError, Source
from tests.conftest import TEST_PASSWORD

UNKNOWN = uuid.UUID(int=0)
ROUTES = [
    ("POST", "/api/chat", {"question": "Halo"}),
    ("GET", "/api/chat/history", None),
    ("GET", f"/api/chat/history/{UNKNOWN}", None),
    ("DELETE", f"/api/chat/history/{UNKNOWN}", None),
    ("PUT", f"/api/chat/messages/{UNKNOWN}/feedback", {"rating": "up"}),
]
MUTATIONS = [route for route in ROUTES if route[0] != "GET"]


@pytest.fixture
def karyawan(login, client):
    login("karyawan_user")
    return client


@pytest.fixture
def generator():
    def use(function):
        app.dependency_overrides[rag_service.get_answer_generator] = lambda: function

    yield use
    app.dependency_overrides.pop(rag_service.get_answer_generator, None)


def ask(client, question="Cara mengajukan cuti?", history_id=None):
    return client.post("/api/chat", json={"question": question, "historyId": history_id})


def detail(client, history_id):
    return client.get(f"/api/chat/history/{history_id}")


def feedback(client, message_id, rating):
    return client.put(f"/api/chat/messages/{message_id}/feedback", json={"rating": rating})


def logs(db, action):
    return db.scalars(
        select(AuditLog).where(AuditLog.action == action).order_by(AuditLog.log_id)
    ).all()


def count(db, model):
    return db.scalar(select(func.count()).select_from(model))


def history_row(db, history_id):
    return db.scalars(
        select(ChatHistory)
        .where(ChatHistory.history_id == uuid.UUID(history_id))
        .execution_options(populate_existing=True)
    ).one()


def message_row(db, message_id):
    return db.scalars(
        select(ChatMessage)
        .where(ChatMessage.message_id == uuid.UUID(message_id))
        .execution_options(populate_existing=True)
    ).one()


def make_chunk(db, name="Panduan.pdf", index=0):
    document = Document(file_name=name, file_type="PDF", file_size_bytes=1, storage_path="x")
    document.chunks = [DocumentChunk(chunk_index=index, chunk_text="isi")]
    db.add(document)
    db.flush()
    return document.chunks[0].chunk_id


@pytest.mark.parametrize(("method", "path", "body"), ROUTES)
def test_tanpa_login_ditolak(seeded, client, method, path, body):
    assert client.request(method, path, json=body).status_code == 401
    assert count(seeded, ChatMessage) == 0


@pytest.mark.parametrize("username", ["super_admin", "auditor_int"])
@pytest.mark.parametrize(("method", "path", "body"), ROUTES)
def test_admin_dan_auditor_ditolak_dan_tercatat(
    login, client, seeded, username, method, path, body
):
    login(username)
    assert client.request(method, path, json=body).status_code == 403
    assert count(seeded, ChatMessage) == 0
    (log,) = logs(seeded, "ACCESS_DENIED")
    assert log.username_snapshot == username
    assert log.detail == f"{method} {path}"


@pytest.mark.parametrize(("method", "path", "body"), MUTATIONS)
def test_origin_asing_ditolak(karyawan, seeded, method, path, body):
    response = karyawan.request(method, path, json=body, headers={"Origin": "https://jahat.test"})
    assert response.status_code == 403
    assert count(seeded, ChatMessage) == 0


def test_pertanyaan_pertama_membuat_percakapan(karyawan, seeded):
    response = ask(karyawan)
    body = response.json()
    assert response.status_code == 200
    assert set(body) == {"historyId", "message"}
    assert set(body["message"]) == {
        "messageId",
        "question",
        "answer",
        "feedback",
        "responseTimeMs",
        "createdAt",
        "sources",
    }
    assert body["message"]["question"] == "Cara mengajukan cuti?"
    assert body["message"]["answer"] == STUB_ANSWER
    assert body["message"]["feedback"] is None
    assert body["message"]["sources"] == []
    assert body["message"]["responseTimeMs"] >= 0

    history = history_row(seeded, body["historyId"])
    owner = seeded.scalar(select(User.username).where(User.user_id == history.user_id))
    assert owner == "karyawan_user"
    row = message_row(seeded, body["message"]["messageId"])
    assert row.answer_text == STUB_ANSWER
    assert row.history_id == history.history_id


def test_pertanyaan_lanjutan_masuk_percakapan_yang_sama(karyawan, seeded):
    first = ask(karyawan, "Satu").json()
    questions = ["Dua", "Tiga", "Empat", "Lima"]
    for question in questions:
        assert ask(karyawan, question, first["historyId"]).json()["historyId"] == first["historyId"]
    body = detail(karyawan, first["historyId"]).json()
    assert [message["question"] for message in body["messages"]] == ["Satu", *questions]
    assert body["title"] == "Satu"
    assert count(seeded, ChatHistory) == 1


@pytest.mark.parametrize(
    ("question", "title"),
    [
        ("Pendek", "Pendek"),
        ("a" * 80, "a" * 50),
        ("baris satu\n  baris\tdua", "baris satu baris dua"),
        ("a" * 49 + " bcd", "a" * 49),
    ],
)
def test_judul_dari_pertanyaan_pertama(karyawan, question, title):
    ask(karyawan, question)
    (item,) = karyawan.get("/api/chat/history").json()["items"]
    assert item["title"] == title


@pytest.mark.parametrize(
    ("raw", "stored"),
    [
        ("  cuti  ", "cuti"),
        ("cu\x00ti", "cuti"),
        ("cu​‮ti", "cuti"),
        ("cuti\U000e0041", "cuti"),
        ("baris\r\nbaru\tlagi", "baris\nbaru\tlagi"),
        ("'; DROP TABLE users; --", "'; DROP TABLE users; --"),
        ("naïve 日本 👍", "naïve 日本 👍"),
    ],
)
def test_karakter_berbahaya_dibuang(karyawan, seeded, raw, stored):
    body = ask(karyawan, raw).json()
    assert body["message"]["question"] == stored
    assert message_row(seeded, body["message"]["messageId"]).question_text == stored


@pytest.mark.parametrize(
    "payload",
    [
        {},
        {"question": None},
        {"question": 1},
        {"question": ""},
        {"question": "   \n\t "},
        {"question": "\x00​"},
        {"question": "x" * 2001},
        {"question": "x", "historyId": "bukan-uuid"},
        {"question": "x", "historyId": 5},
    ],
)
def test_input_tidak_valid(karyawan, seeded, payload):
    response = karyawan.post("/api/chat", json=payload)
    assert response.status_code == 422
    assert count(seeded, ChatMessage) == 0


def test_surrogate_tunggal_tidak_menjadi_galat_server(karyawan):
    response = karyawan.post(
        "/api/chat",
        content=b'{"question": "a\\ud800b"}',
        headers={"Content-Type": "application/json"},
    )
    assert response.status_code == 422


def test_panjang_maksimum_diterima(karyawan):
    assert ask(karyawan, "x" * 2000).status_code == 200


@pytest.mark.parametrize("path", ["history/bukan-uuid", "history?limit=0", "history?limit=101"])
def test_parameter_riwayat_tidak_valid(karyawan, path):
    assert karyawan.get(f"/api/chat/{path}").status_code == 422


def test_offset_negatif_ditolak(karyawan):
    assert karyawan.get("/api/chat/history?offset=-1").status_code == 422


def test_riwayat_terbaru_di_atas_dan_dipaginasi(karyawan):
    ids = [ask(karyawan, f"Pertanyaan {n}").json()["historyId"] for n in range(3)]
    ask(karyawan, "Lanjutan", ids[0])
    body = karyawan.get("/api/chat/history").json()
    assert [item["historyId"] for item in body["items"]] == [ids[0], ids[2], ids[1]]
    assert body["total"] == 3
    page = karyawan.get("/api/chat/history?limit=1&offset=1").json()
    assert [item["historyId"] for item in page["items"]] == [ids[2]]
    assert page["total"] == 3


def test_riwayat_kosong(karyawan):
    assert karyawan.get("/api/chat/history").json() == {"items": [], "total": 0}


def test_pesan_baru_memperbarui_waktu_percakapan(karyawan, seeded):
    history_id = ask(karyawan).json()["historyId"]
    row = history_row(seeded, history_id)
    created, before = row.created_at, row.updated_at
    ask(karyawan, "Lagi", history_id)
    row = history_row(seeded, history_id)
    assert row.updated_at > before
    assert row.created_at == created


@pytest.mark.parametrize("other", ["maya_hr", "alex_ceo"])
def test_percakapan_orang_lain_seperti_tidak_ada(login, client, seeded, other):
    login("karyawan_user")
    body = ask(client, "Rahasia milik karyawan").json()
    history_id, message_id = body["historyId"], body["message"]["messageId"]
    before = history_row(seeded, history_id).updated_at

    login(other)
    foreign = [
        ask(client, "Menyusup", history_id),
        detail(client, history_id),
        client.delete(f"/api/chat/history/{history_id}"),
        feedback(client, message_id, "down"),
    ]
    missing = [
        ask(client, "Menyusup", str(UNKNOWN)),
        detail(client, UNKNOWN),
        client.delete(f"/api/chat/history/{UNKNOWN}"),
        feedback(client, UNKNOWN, "down"),
    ]
    assert [r.status_code for r in foreign] == [404] * 4
    assert [r.text for r in foreign] == [r.text for r in missing]
    assert client.get("/api/chat/history").json() == {"items": [], "total": 0}
    assert history_row(seeded, history_id).updated_at == before
    assert message_row(seeded, message_id).feedback_rating is None
    assert count(seeded, ChatMessage) == 1


def test_hapus_percakapan(karyawan, seeded):
    removed = ask(karyawan, "Dihapus").json()["historyId"]
    kept = ask(karyawan, "Disimpan").json()["historyId"]
    response = karyawan.delete(f"/api/chat/history/{removed}")
    assert response.status_code == 204
    assert response.content == b""
    assert detail(karyawan, removed).status_code == 404
    assert karyawan.delete(f"/api/chat/history/{removed}").status_code == 404
    assert detail(karyawan, kept).status_code == 200
    assert count(seeded, ChatMessage) == 1
    (log,) = logs(seeded, "CHAT_DELETED")
    assert removed in log.detail
    assert log.username_snapshot == "karyawan_user"


def test_audit_pertanyaan_tetap_ada_setelah_percakapan_dihapus(karyawan, seeded):
    history_id = ask(karyawan, "Pertanyaan teraudit").json()["historyId"]
    karyawan.delete(f"/api/chat/history/{history_id}")
    (log,) = logs(seeded, "QUERY")
    assert log.detail == "Pertanyaan teraudit"


def test_setiap_pertanyaan_tercatat_satu_kali(karyawan, seeded):
    ask(karyawan, "Teks kueri")
    (log,) = logs(seeded, "QUERY")
    assert log.username_snapshot == "karyawan_user"
    assert log.user_id is not None
    assert log.detail == "Teks kueri"
    assert log.documents == []
    assert log.ip_address == "testclient"
    assert log.status == AuditStatus.BERHASIL


def test_membuka_riwayat_tidak_memicu_kueri(karyawan, seeded):
    history_id = ask(karyawan).json()["historyId"]
    detail(karyawan, history_id)
    karyawan.get("/api/chat/history")
    assert len(logs(seeded, "QUERY")) == 1


@pytest.mark.parametrize(
    ("rating", "stored"),
    [("up", FeedbackRating.LIKE), ("down", FeedbackRating.DISLIKE)],
)
def test_feedback_tersimpan(karyawan, seeded, rating, stored):
    body = ask(karyawan).json()
    message_id = body["message"]["messageId"]
    response = feedback(karyawan, message_id, rating)
    assert response.status_code == 200
    assert response.json() == {"messageId": message_id, "feedback": rating}
    row = message_row(seeded, message_id)
    assert row.feedback_rating == stored
    assert row.feedback_timestamp is not None
    (message,) = detail(karyawan, body["historyId"]).json()["messages"]
    assert message["feedback"] == rating


def test_feedback_diubah_lalu_dibatalkan(karyawan, seeded):
    message_id = ask(karyawan).json()["message"]["messageId"]
    feedback(karyawan, message_id, "up")
    first = message_row(seeded, message_id).feedback_timestamp
    feedback(karyawan, message_id, "down")
    row = message_row(seeded, message_id)
    assert row.feedback_rating == FeedbackRating.DISLIKE
    assert row.feedback_timestamp > first
    assert feedback(karyawan, message_id, None).json()["feedback"] is None
    row = message_row(seeded, message_id)
    assert row.feedback_rating is None
    assert row.feedback_timestamp is None


@pytest.mark.parametrize("target", [0, 1, 2])
def test_feedback_hanya_mengubah_satu_pesan(karyawan, seeded, target):
    history_id = ask(karyawan).json()["historyId"]
    ask(karyawan, "Lagi", history_id)
    ask(karyawan, "Percakapan lain")
    ids = [
        str(value)
        for value in seeded.scalars(select(ChatMessage.message_id).order_by(ChatMessage.created_at))
    ]
    feedback(karyawan, ids[target], "up")
    rated = [message_row(seeded, value).feedback_rating is not None for value in ids]
    assert rated == [index == target for index in range(3)]


def test_feedback_tidak_mengubah_urutan_riwayat(karyawan):
    old = ask(karyawan, "Lama").json()
    new = ask(karyawan, "Baru").json()
    feedback(karyawan, old["message"]["messageId"], "up")
    items = karyawan.get("/api/chat/history").json()["items"]
    assert [item["historyId"] for item in items] == [new["historyId"], old["historyId"]]


@pytest.mark.parametrize("payload", [{}, {"rating": "LIKE"}, {"rating": ""}, {"rating": 1}])
def test_feedback_tidak_valid(karyawan, seeded, payload):
    message_id = ask(karyawan).json()["message"]["messageId"]
    response = karyawan.put(f"/api/chat/messages/{message_id}/feedback", json=payload)
    assert response.status_code == 422
    assert message_row(seeded, message_id).feedback_rating is None


def test_sitasi_disimpan_dan_ditampilkan(karyawan, seeded, generator):
    chunks = [make_chunk(seeded, name) for name in ("B.pdf", "A.pdf", "C.pdf")]
    other = DocumentChunk(
        document_id=seeded.get(DocumentChunk, chunks[0]).document_id, chunk_index=1, chunk_text="x"
    )
    seeded.add(other)
    seeded.flush()
    sources = (
        Source(chunks[0], "B.pdf", Decimal("0.9123")),
        Source(other.chunk_id, "B.pdf", Decimal("0.8")),
        Source(chunks[1], "A.pdf", Decimal("0.7")),
        Source(chunks[2], "C.pdf", Decimal("0.6")),
    )
    generator(lambda question, user_id: Answer("Jawaban", sources))
    body = ask(karyawan).json()
    expected = [
        {"documentName": "B.pdf", "similarityScore": 0.9123},
        {"documentName": "B.pdf", "similarityScore": 0.8},
        {"documentName": "A.pdf", "similarityScore": 0.7},
        {"documentName": "C.pdf", "similarityScore": 0.6},
    ]
    assert body["message"]["sources"] == expected
    (message,) = detail(karyawan, body["historyId"]).json()["messages"]
    assert message["sources"] == expected
    stored = seeded.scalars(select(MessageSource.chunk_id).order_by(MessageSource.source_id)).all()
    assert stored == [source.chunk_id for source in sources]
    (log,) = logs(seeded, "QUERY")
    assert log.documents == ["B.pdf", "A.pdf", "C.pdf"]


def test_sitasi_tetap_tampil_setelah_dokumen_dihapus(karyawan, seeded, generator):
    chunk_id = make_chunk(seeded)
    generator(lambda question, user_id: Answer("J", (Source(chunk_id, "Panduan.pdf", Decimal(1)),)))
    history_id = ask(karyawan).json()["historyId"]
    seeded.execute(delete(Document))
    (message,) = detail(karyawan, history_id).json()["messages"]
    assert message["sources"] == [{"documentName": "Panduan.pdf", "similarityScore": 1.0}]


def test_penyusun_jawaban_menerima_pertanyaan_bersih_dan_pengguna(karyawan, seeded, generator):
    calls = []
    generator(lambda question, user_id: calls.append((question, user_id)) or Answer("J"))
    ask(karyawan, "  cu\x00ti ")
    user_id = seeded.scalar(select(User.user_id).where(User.username == "karyawan_user"))
    assert calls == [("cuti", user_id)]


def test_tidak_ada_transaksi_terbuka_selama_jawaban_disusun(karyawan, seeded, generator):
    states = []
    generator(lambda question, user_id: states.append(seeded.in_transaction()) or Answer("J"))
    assert ask(karyawan).status_code == 200
    assert states == [False]


@pytest.mark.parametrize("error", [AnswerUnavailableError(), RuntimeError("kunci-rahasia")])
def test_kegagalan_jawaban(karyawan, seeded, generator, caplog, error):
    def broken(question, user_id):
        raise error

    generator(broken)
    response = ask(karyawan, "Pertanyaan gagal")
    body = response.json()
    assert response.status_code == 503
    assert set(body) == {"message", "historyId", "messageId"}
    assert "rahasia" not in response.text + caplog.text
    assert "Pertanyaan gagal" not in caplog.text
    (message,) = detail(karyawan, body["historyId"]).json()["messages"]
    assert message["messageId"] == body["messageId"]
    assert message["question"] == "Pertanyaan gagal"
    assert message["answer"] is None
    assert message["responseTimeMs"] is None
    (log,) = logs(seeded, "QUERY")
    assert log.status == AuditStatus.GAGAL
    assert log.detail == "Pertanyaan gagal"
    assert feedback(karyawan, body["messageId"], "up").status_code == 409
    assert message_row(seeded, body["messageId"]).feedback_rating is None


def test_bisa_bertanya_lagi_setelah_gagal(karyawan, generator):
    def broken(question, user_id):
        raise AnswerUnavailableError

    generator(broken)
    history_id = ask(karyawan).json()["historyId"]
    generator(lambda question, user_id: Answer("Pulih"))
    assert ask(karyawan, "Ulang", history_id).json()["message"]["answer"] == "Pulih"
    messages = detail(karyawan, history_id).json()["messages"]
    assert [message["answer"] for message in messages] == [None, "Pulih"]


def test_percakapan_dihapus_selagi_jawaban_disusun(karyawan, seeded, generator):
    def slow(question, user_id):
        seeded.execute(delete(ChatHistory))
        seeded.commit()
        return Answer("Terlambat")

    generator(slow)
    assert ask(karyawan, "Tetap teraudit").status_code == 404
    assert count(seeded, ChatMessage) == 0
    (log,) = logs(seeded, "QUERY")
    assert log.detail == "Tetap teraudit"


def test_waktu_respons_hanya_mengukur_penyusunan_jawaban(karyawan, generator):
    def slow(question, user_id):
        threading.Event().wait(0.05)
        return Answer("J")

    generator(slow)
    assert 50 <= ask(karyawan).json()["message"]["responseTimeMs"] < 1000


def test_jawaban_sementara_tidak_dipakai_di_production(karyawan, seeded, monkeypatch):
    monkeypatch.setattr(get_settings(), "app_env", "production")
    monkeypatch.setattr(get_settings(), "app_origins", ["https://scca.test"])
    response = karyawan.post(
        "/api/chat", json={"question": "Halo"}, headers={"Origin": "https://scca.test"}
    )
    assert response.status_code == 503
    assert STUB_ANSWER not in response.text


@pytest.fixture
def real_engine(engine, database_url):
    """Salinan database test sekali pakai, karena audit_logs tidak bisa dibersihkan."""
    name = f"chat_{uuid.uuid4().hex[:12]}_test"
    engine.dispose()
    admin = create_engine(database_url.set(database="postgres"), isolation_level="AUTOCOMMIT")
    with admin.connect() as connection:
        connection.exec_driver_sql(f'CREATE DATABASE "{name}" TEMPLATE "{database_url.database}"')
    copy = create_engine(database_url.set(database=name))
    yield copy
    copy.dispose()
    with admin.connect() as connection:
        connection.exec_driver_sql(f'DROP DATABASE "{name}" WITH (FORCE)')
    admin.dispose()


@pytest.fixture
def real_client(real_engine):
    """Setiap request memakai koneksi sendiri, seperti saat aplikasi berjalan."""
    with Session(real_engine) as db:
        seed(db, TEST_PASSWORD)
        db.commit()

    def sessions():
        with Session(real_engine) as db:
            yield db

    app.dependency_overrides[get_db] = sessions
    with TestClient(app) as client:
        client.post("/api/login", json={"username": "karyawan_user", "password": TEST_PASSWORD})
        yield client
    app.dependency_overrides.clear()


def test_data_benar_benar_tersimpan_antar_koneksi(real_client, real_engine, generator):
    body = ask(real_client).json()
    message_id = body["message"]["messageId"]
    assert feedback(real_client, message_id, "up").status_code == 200

    def broken(question, user_id):
        raise AnswerUnavailableError

    generator(broken)
    assert ask(real_client, "Gagal", body["historyId"]).status_code == 503
    with Session(real_engine) as db:
        assert message_row(db, message_id).feedback_rating == FeedbackRating.LIKE
        assert message_row(db, message_id).answer_text == STUB_ANSWER
        statuses = [log.status for log in logs(db, "QUERY")]
        assert statuses == [AuditStatus.BERHASIL, AuditStatus.GAGAL]
    real_client.delete(f"/api/chat/history/{body['historyId']}")
    with Session(real_engine) as db:
        assert count(db, ChatHistory) == 0
        assert len(logs(db, "CHAT_DELETED")) == 1


def test_hapus_paralel_selagi_menjawab(real_client, real_engine, generator):
    first = ask(real_client).json()["historyId"]
    entered, release = threading.Event(), threading.Event()

    def slow(question, user_id):
        entered.set()
        release.wait(5)
        return Answer("Terlambat")

    generator(slow)
    results = []
    thread = threading.Thread(target=lambda: results.append(ask(real_client, "Lambat", first)))
    thread.start()
    assert entered.wait(5)
    deleted = real_client.delete(f"/api/chat/history/{first}")
    release.set()
    thread.join(5)
    assert deleted.status_code == 204
    assert results[0].status_code == 404
    with Session(real_engine) as db:
        assert [log.detail for log in logs(db, "QUERY")][-1] == "Lambat"
        assert count(db, MessageSource) == 0
