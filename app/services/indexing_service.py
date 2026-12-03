"""Pengindeksan dokumen (UC-08 langkah 23-25). Berjalan di thread sendiri, satu proses sekaligus."""

import logging
import threading
import uuid
from collections.abc import Sequence

from sqlalchemy import Connection, Engine, delete, func, or_, select, update
from sqlalchemy.orm import Session

from app.core.database import get_engine
from app.core.exceptions import ConflictError
from app.models import AuditStatus, Document, DocumentChunk, IndexJob, IndexStatus, JobStatus
from app.services import audit_service, chunking, document_storage, text_extraction
from app.services.audit_service import AuditAction
from app.services.auth_service import CurrentUser
from app.services.embedding import Embedder

INDEX_LOCK = 0x5CCA_1DE8
STOPPED = "Proses terhenti sebelum selesai."

logger = logging.getLogger(__name__)
_threads: list[threading.Thread] = []


def get_index_engine() -> Engine:
    return get_engine()


def start_job(
    engine: Engine, current: CurrentUser, embedder: Embedder, ip_address: str
) -> IndexJob:
    """Kunci dipegang koneksi pekerja. Jika proses mati, kunci terlepas dengan sendirinya."""
    connection = engine.connect()
    try:
        if not connection.scalar(select(func.pg_try_advisory_lock(INDEX_LOCK))):
            raise ConflictError("Proses indeks sedang berjalan.")
        connection.commit()
        with Session(connection, expire_on_commit=False) as db:
            job, document_ids = _create_job(db, current, embedder, ip_address)
            db.commit()
    except BaseException:
        connection.invalidate()
        raise
    thread = threading.Thread(
        target=_run, args=(connection, job.job_id, document_ids, embedder), daemon=True
    )
    _threads[:] = [running for running in _threads if running.is_alive()]
    _threads.append(thread)
    thread.start()
    return job


def _create_job(
    db: Session, current: CurrentUser, embedder: Embedder, ip_address: str
) -> tuple[IndexJob, list[uuid.UUID]]:
    db.execute(
        update(IndexJob)
        .where(IndexJob.status == JobStatus.RUNNING)
        .values(status=JobStatus.FAILED, error_message=STOPPED, finished_at=func.now())
    )
    outdated = select(DocumentChunk.document_id).where(
        or_(
            DocumentChunk.embedding_model.is_distinct_from(embedder.model_name),
            DocumentChunk.embedding.is_(None),
        )
    )
    document_ids = list(
        db.scalars(
            select(Document.document_id)
            .where(
                or_(
                    Document.index_status != IndexStatus.INDEXED,
                    Document.document_id.in_(outdated),
                )
            )
            .order_by(Document.uploaded_at, Document.document_id)
        )
    )
    job = IndexJob(triggered_by=current.user.user_id)
    db.add(job)
    db.flush()
    audit_service.record(
        db,
        AuditAction.INDEX_STARTED,
        AuditStatus.BERHASIL,
        detail=f"Indeks {job.job_id}, {len(document_ids)} dokumen",
        ip_address=ip_address,
        user=current.user,
    )
    db.refresh(job)
    return job, document_ids


def _run(
    connection: Connection,
    job_id: uuid.UUID,
    document_ids: Sequence[uuid.UUID],
    embedder: Embedder,
) -> None:
    processed = failed = 0
    try:
        for document_id in document_ids:
            try:
                processed += _index_document(connection, document_id, embedder)
            except Exception as error:
                connection.rollback()
                if _set_status(connection, document_id, IndexStatus.FAILED):
                    logger.error("Dokumen %s gagal diindeks: %s", document_id, type(error).__name__)
                    failed += 1
            _update_job(connection, job_id, documents_processed=processed)
        _update_job(
            connection,
            job_id,
            status=JobStatus.FAILED if failed else JobStatus.SUCCESS,
            error_message=f"{failed} dokumen gagal diindeks." if failed else None,
            finished_at=func.clock_timestamp(),
        )
    except Exception:
        logger.exception("Proses indeks %s terhenti", job_id)
    finally:
        _release(connection)


def _release(connection: Connection) -> None:
    """Koneksi dibuang jika kunci gagal dilepas, agar kunci tidak ikut kembali ke pool."""
    try:
        connection.rollback()
        connection.execute(select(func.pg_advisory_unlock(INDEX_LOCK)))
        connection.commit()
    except Exception:
        connection.invalidate()
        raise
    finally:
        connection.close()


def _update_job(connection: Connection, job_id: uuid.UUID, **values: object) -> None:
    with Session(connection) as db:
        db.execute(update(IndexJob).where(IndexJob.job_id == job_id).values(**values))
        db.commit()


def _set_status(connection: Connection, document_id: uuid.UUID, status: IndexStatus) -> bool:
    """False jika dokumen sudah dihapus selagi diproses."""
    with Session(connection) as db:
        result = db.execute(
            update(Document).where(Document.document_id == document_id).values(index_status=status)
        )
        db.commit()
    return result.rowcount > 0


def _index_document(connection: Connection, document_id: uuid.UUID, embedder: Embedder) -> bool:
    """Potongan lama diganti dalam satu transaksi, sehingga pencarian tidak melihat campuran."""
    with Session(connection) as db:
        document = db.get(Document, document_id, with_for_update=True)
        if document is None:
            return False
        document.index_status = IndexStatus.INDEXING
        file_type = document.file_type
        db.commit()

    blocks = text_extraction.extract(document_storage.get_path(document_id), file_type)
    chunks = chunking.split_chunks(blocks, embedder.count_tokens)
    if not chunks:
        raise text_extraction.ExtractionError("Dokumen tidak berisi teks.")
    vectors = embedder.embed(chunks)

    with Session(connection) as db:
        document = db.get(Document, document_id, with_for_update=True, populate_existing=True)
        if document is None:
            return False
        db.execute(delete(DocumentChunk).where(DocumentChunk.document_id == document_id))
        db.add_all(
            DocumentChunk(
                document_id=document_id,
                chunk_index=index,
                chunk_text=text,
                token_count=embedder.count_tokens(text),
                embedding=vector,
                embedding_model=embedder.model_name,
            )
            for index, (text, vector) in enumerate(zip(chunks, vectors, strict=True))
        )
        document.index_status = IndexStatus.INDEXED
        document.indexed_at = func.clock_timestamp()
        db.commit()
    return True


def wait_for_jobs(timeout: float = 30) -> None:
    while _threads:
        _threads.pop().join(timeout)


def list_jobs(db: Session, limit: int) -> list[IndexJob]:
    return list(
        db.scalars(
            select(IndexJob)
            .order_by(IndexJob.started_at.desc(), IndexJob.job_id)
            .limit(limit)
            .execution_options(populate_existing=True)
        )
    )
