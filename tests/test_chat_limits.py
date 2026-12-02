"""Batas pertanyaan per pengguna."""

import threading
from datetime import timedelta

from sqlalchemy import func, select

from app.core.config import get_settings
from app.main import app
from app.models import AuditLog, ChatHistory, ChatMessage, User
from app.services import chat_service, rag_service
from app.services.rag_service import Answer


def ask(client, question="Halo"):
    return client.post("/api/chat", json={"question": question})


def get_user_id(db, username="karyawan_user"):
    return db.scalar(select(User.user_id).where(User.username == username))


def test_batas_per_jam(login, client, seeded, monkeypatch):
    monkeypatch.setattr(get_settings(), "max_questions_per_hour", 2)
    login("karyawan_user")
    assert [ask(client).status_code for _ in range(3)] == [200, 200, 429]
    assert ask(client).json() == {"message": "Batas pertanyaan per jam tercapai. Coba lagi nanti."}
    assert seeded.scalar(select(func.count()).select_from(ChatMessage)) == 2
    login("maya_hr")
    assert ask(client).status_code == 200


def test_pertanyaan_lebih_dari_satu_jam_tidak_dihitung(login, client, seeded, monkeypatch):
    monkeypatch.setattr(get_settings(), "max_questions_per_hour", 2)
    login("karyawan_user")
    seeded.add_all(
        AuditLog(
            user_id=get_user_id(seeded),
            action="QUERY",
            status="BERHASIL",
            created_at=func.now() - timedelta(minutes=minutes),
        )
        for minutes in (61, 120, 59)
    )
    seeded.flush()
    assert [ask(client).status_code for _ in range(2)] == [200, 429]


def test_menghapus_percakapan_tidak_mereset_batas(login, client, seeded, monkeypatch):
    monkeypatch.setattr(get_settings(), "max_questions_per_hour", 1)
    login("karyawan_user")
    history_id = ask(client).json()["historyId"]
    client.delete(f"/api/chat/history/{history_id}")
    assert ask(client).status_code == 429


def add_unanswered(db, count, age=timedelta(0)):
    history = ChatHistory(user_id=get_user_id(db), title="x")
    history.messages = [
        ChatMessage(question_text="q", created_at=func.clock_timestamp() - age)
        for _ in range(count)
    ]
    db.add(history)
    db.flush()


def test_batas_pertanyaan_yang_sedang_diproses(login, client, seeded):
    login("karyawan_user")
    add_unanswered(seeded, chat_service.MAX_IN_FLIGHT)
    response = ask(client)
    assert response.status_code == 429
    assert "sedang diproses" in response.json()["message"]


def test_pertanyaan_lama_tanpa_jawaban_tidak_menghalangi(login, client, seeded):
    login("karyawan_user")
    window = timedelta(seconds=get_settings().llm_timeout_seconds + 31)
    add_unanswered(seeded, chat_service.MAX_IN_FLIGHT, age=window)
    assert ask(client).status_code == 200


def test_pertanyaan_pengguna_lain_tidak_dihitung(login, client, seeded):
    add_unanswered(seeded, chat_service.MAX_IN_FLIGHT)
    login("maya_hr")
    assert ask(client).status_code == 200


def test_lonjakan_paralel_dibatasi(real_client):
    entered, release = threading.Semaphore(0), threading.Event()

    def slow(question, hits):
        entered.release()
        release.wait(10)
        return Answer("J")

    app.dependency_overrides[rag_service.get_answer_generator] = lambda: slow
    results = []
    threads = [
        threading.Thread(target=lambda: results.append(ask(real_client).status_code))
        for _ in range(chat_service.MAX_IN_FLIGHT + 2)
    ]
    try:
        for thread in threads:
            thread.start()
        for _ in range(chat_service.MAX_IN_FLIGHT):
            assert entered.acquire(timeout=10)
        while len(results) < 2:
            threading.Event().wait(0.05)
    finally:
        release.set()
        for thread in threads:
            thread.join(10)
        app.dependency_overrides.pop(rag_service.get_answer_generator, None)
    assert sorted(results) == [200] * chat_service.MAX_IN_FLIGHT + [429, 429]
