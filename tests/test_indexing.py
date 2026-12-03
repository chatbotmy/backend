"""Pengindeksan dokumen (UC-08 langkah 23-25)."""

import contextlib

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, func, select, text, update
from sqlalchemy.orm import Session
from sqlalchemy.pool import NullPool

from app.main import app
from app.models import AuditLog, Document, DocumentChunk, IndexJob
from app.services import indexing_service, text_extraction
from tests.documents import make_docx, make_pdf

URL = "/api/admin/documents"


@pytest.fixture
def admin_client(real_login):
    return real_login("super_admin")


@pytest.fixture
def upload(admin_client):
    ids = [
        item["classificationId"] for item in admin_client.get("/api/admin/classifications").json()
    ]

    def _upload(name, content):
        response = admin_client.post(
            URL, files={"file": (name, content)}, data={"classificationIds": str(ids[0])}
        )
        assert response.status_code == 201
        return response.json()["documentId"]

    return _upload


def run_index(client):
    response = client.post(f"{URL}/index")
    indexing_service.wait_for_jobs()
    return response


def documents(engine):
    with Session(engine) as db:
        return {
            row.file_name: row
            for row in db.scalars(select(Document).execution_options(populate_existing=True))
        }


def jobs(engine):
    with Session(engine) as db:
        return db.scalars(select(IndexJob).order_by(IndexJob.started_at)).all()


def chunks(engine, document_id=None):
    with Session(engine) as db:
        query = select(DocumentChunk).order_by(DocumentChunk.chunk_index)
        if document_id:
            query = query.where(DocumentChunk.document_id == document_id)
        return db.scalars(query).all()


def test_indeks_semua_dokumen_baru(admin_client, upload, real_engine, fake_embedder):
    upload("cuti.pdf", make_pdf("Cuti tahunan dua belas hari kerja."))
    upload("wfh.docx", make_docx(["Kerja dari rumah dua hari seminggu."]))
    upload("catatan.txt", b"Kata sandi diganti setiap sembilan puluh hari.")
    response = run_index(admin_client)
    assert response.status_code == 202
    body = response.json()
    assert body["status"] == "RUNNING"
    assert set(body) == {
        "jobId",
        "status",
        "documentsProcessed",
        "errorMessage",
        "startedAt",
        "finishedAt",
    }
    rows = documents(real_engine)
    assert {row.index_status for row in rows.values()} == {"INDEXED"}
    assert all(row.indexed_at is not None for row in rows.values())
    (job,) = jobs(real_engine)
    assert (job.status, job.documents_processed, job.error_message) == ("SUCCESS", 3, None)
    assert job.finished_at is not None
    (chunk,) = chunks(real_engine, rows["cuti.pdf"].document_id)
    assert chunk.chunk_text == "Cuti tahunan dua belas hari kerja."
    assert chunk.embedding_model == fake_embedder.model_name
    assert chunk.token_count == 6
    assert list(chunk.embedding) == pytest.approx(fake_embedder.vector(chunk.chunk_text), abs=1e-6)
    with Session(real_engine) as db:
        (log,) = db.scalars(select(AuditLog).where(AuditLog.action == "INDEX_STARTED"))
        assert log.username_snapshot == "super_admin"
        assert log.detail == f"Indeks {body['jobId']}, 3 dokumen"


def test_dokumen_terindeks_tidak_diproses_ulang(admin_client, upload, real_engine):
    upload("a.txt", b"Satu.")
    run_index(admin_client)
    upload("b.txt", b"Dua.")
    run_index(admin_client)
    assert [job.documents_processed for job in jobs(real_engine)] == [1, 1]


def test_ganti_model_mengindeks_ulang(admin_client, upload, real_engine, fake_embedder):
    document_id = upload("a.txt", b"Satu dua.")
    run_index(admin_client)
    fake_embedder.model_name = "uji/model-baru"
    run_index(admin_client)
    (chunk,) = chunks(real_engine, document_id)
    assert chunk.embedding_model == "uji/model-baru"
    assert [job.documents_processed for job in jobs(real_engine)] == [1, 1]


def test_potongan_lama_diganti(admin_client, upload, real_engine, monkeypatch):
    document_id = upload("a.txt", b"Satu.")
    run_index(admin_client)
    with Session(real_engine) as db:
        db.execute(update(Document).values(index_status="PENDING"))
        db.commit()
    monkeypatch.setattr(text_extraction, "extract", lambda path, kind: ["Isi baru. Kedua."])
    run_index(admin_client)
    assert [chunk.chunk_text for chunk in chunks(real_engine, document_id)] == ["Isi baru. Kedua."]


def test_dokumen_gagal_tidak_menghentikan_yang_lain(admin_client, upload, real_engine, caplog):
    upload("rusak.pdf", b"%PDF-1.4 rusak")
    upload("kosong.docx", make_docx([""]))
    upload("baik.txt", b"Isi baik.")
    run_index(admin_client)
    rows = documents(real_engine)
    assert rows["rusak.pdf"].index_status == "FAILED"
    assert rows["kosong.docx"].index_status == "FAILED"
    assert rows["baik.txt"].index_status == "INDEXED"
    (job,) = jobs(real_engine)
    assert (job.status, job.documents_processed) == ("FAILED", 1)
    assert job.error_message == "2 dokumen gagal diindeks."
    assert "ExtractionError" in caplog.text
    assert "Isi baik" not in caplog.text


def test_dokumen_gagal_dicoba_lagi(admin_client, upload, real_engine, monkeypatch):
    upload("a.txt", b"Isi.")

    def broken(path, kind):
        raise text_extraction.ExtractionError

    original = text_extraction.extract
    monkeypatch.setattr(text_extraction, "extract", broken)
    run_index(admin_client)
    monkeypatch.setattr(text_extraction, "extract", original)
    run_index(admin_client)
    assert documents(real_engine)["a.txt"].index_status == "INDEXED"


def test_dokumen_dihapus_selagi_diindeks(admin_client, upload, real_engine, monkeypatch):
    removed = upload("hapus.txt", b"Isi.")
    upload("lain.txt", b"Lain.")
    original = text_extraction.extract

    def delete_first(path, kind):
        if path.name == removed:
            assert admin_client.delete(f"{URL}/{removed}").status_code == 204
        return original(path, kind)

    monkeypatch.setattr(text_extraction, "extract", delete_first)
    run_index(admin_client)
    (job,) = jobs(real_engine)
    assert (job.status, job.documents_processed) == ("SUCCESS", 1)
    assert list(documents(real_engine)) == ["lain.txt"]
    assert len(chunks(real_engine)) == 1


def test_hanya_satu_proses_sekaligus(admin_client, upload, real_engine):
    upload("a.txt", b"Isi.")
    with real_engine.connect() as other:
        other.execute(select(func.pg_advisory_lock(indexing_service.INDEX_LOCK)))
        response = admin_client.post(f"{URL}/index")
        assert response.status_code == 409
        assert response.json() == {"message": "Proses indeks sedang berjalan."}
        other.execute(select(func.pg_advisory_unlock(indexing_service.INDEX_LOCK)))
    assert jobs(real_engine) == []
    assert run_index(admin_client).status_code == 202


def test_proses_yang_mati_dipulihkan(admin_client, upload, real_engine):
    upload("a.txt", b"Isi.")
    with Session(real_engine) as db:
        db.add(IndexJob(status="RUNNING"))
        db.execute(update(Document).values(index_status="INDEXING"))
        db.commit()
    run_index(admin_client)
    old, new = jobs(real_engine)
    assert (old.status, old.error_message) == ("FAILED", indexing_service.STOPPED)
    assert old.finished_at is not None
    assert new.status == "SUCCESS"
    assert documents(real_engine)["a.txt"].index_status == "INDEXED"


def test_kunci_dilepas_walau_proses_galat(admin_client, upload, real_engine, monkeypatch):
    upload("a.txt", b"Isi.")

    def broken(*args, **kwargs):
        raise RuntimeError

    original = indexing_service._update_job
    monkeypatch.setattr(indexing_service, "_update_job", broken)
    run_index(admin_client)
    monkeypatch.setattr(indexing_service, "_update_job", original)
    with real_engine.connect() as other:
        assert other.scalar(select(func.pg_try_advisory_lock(indexing_service.INDEX_LOCK)))
        other.execute(select(func.pg_advisory_unlock(indexing_service.INDEX_LOCK)))


def lock_is_free(engine):
    """Diperiksa dari sesi database baru, karena kunci dapat diambil ulang oleh sesi pemiliknya."""
    fresh = create_engine(engine.url, poolclass=NullPool)
    try:
        with fresh.connect() as connection:
            free = connection.scalar(select(func.pg_try_advisory_lock(indexing_service.INDEX_LOCK)))
            connection.execute(select(func.pg_advisory_unlock(indexing_service.INDEX_LOCK)))
            return free
    finally:
        fresh.dispose()


def test_kunci_dilepas_jika_pembuatan_proses_gagal(admin_client, upload, real_engine, monkeypatch):
    upload("a.txt", b"Isi.")

    def broken(*args, **kwargs):
        raise RuntimeError

    original = indexing_service.audit_service.record
    monkeypatch.setattr(indexing_service.audit_service, "record", broken)
    quiet = TestClient(app, cookies=dict(admin_client.cookies), raise_server_exceptions=False)
    assert quiet.post(f"{URL}/index").status_code == 500
    monkeypatch.setattr(indexing_service.audit_service, "record", original)
    assert lock_is_free(real_engine)
    assert run_index(admin_client).status_code == 202


def test_kunci_dilepas_jika_pelepasan_kunci_gagal(admin_client, upload, real_engine, monkeypatch):
    upload("a.txt", b"Isi.")
    original = indexing_service._release

    def broken():
        raise RuntimeError

    def release(connection):
        monkeypatch.setattr(connection, "rollback", broken)
        with contextlib.suppress(RuntimeError):
            original(connection)

    monkeypatch.setattr(indexing_service, "_release", release)
    run_index(admin_client)
    monkeypatch.setattr(indexing_service, "_release", original)
    assert lock_is_free(real_engine)


def test_tanpa_dokumen(admin_client, real_engine):
    assert run_index(admin_client).status_code == 202
    (job,) = jobs(real_engine)
    assert (job.status, job.documents_processed) == ("SUCCESS", 0)


def test_koneksi_pekerja_ditutup(admin_client, upload, real_engine):
    upload("a.txt", b"Isi.")
    run_index(admin_client)
    with real_engine.connect() as connection:
        busy = connection.scalar(
            text(
                "select count(*) from pg_stat_activity "
                "where datname = current_database() and pid <> pg_backend_pid() "
                "and state like 'idle in transaction%'"
            )
        )
    assert busy == 0


def test_daftar_proses_indeks(admin_client, upload):
    upload("a.txt", b"Isi.")
    run_index(admin_client)
    run_index(admin_client)
    items = admin_client.get("/api/admin/index-jobs").json()
    assert [item["documentsProcessed"] for item in items] == [0, 1]
    assert all(item["status"] == "SUCCESS" for item in items)
    assert len(admin_client.get("/api/admin/index-jobs?limit=1").json()) == 1


@pytest.mark.parametrize("limit", [0, 101, "x"])
def test_batas_daftar_tidak_valid(admin_client, limit):
    assert admin_client.get(f"/api/admin/index-jobs?limit={limit}").status_code == 422
