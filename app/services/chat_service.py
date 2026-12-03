"""Alur tanya jawab (UC-04) dan penghapusan percakapan."""

import logging
import time
import uuid
from dataclasses import dataclass
from datetime import timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.exceptions import AppError
from app.models import AuditLog, AuditStatus, ChatHistory, ChatMessage
from app.services import audit_service, history_service, retrieval_service
from app.services.audit_service import AuditAction
from app.services.auth_service import CurrentUser
from app.services.embedding import Embedder
from app.services.rag_service import Answer, AnswerGenerator, AnswerUnavailableError
from app.services.retrieval_service import Hit

logger = logging.getLogger(__name__)
MAX_IN_FLIGHT = 3


class HistoryNotFoundError(Exception):
    pass


class TooManyQuestionsError(AppError):
    status_code = 429


@dataclass
class QuestionFailedError(Exception):
    history_id: uuid.UUID
    message_id: uuid.UUID


def ask(
    db: Session,
    current: CurrentUser,
    question: str,
    history_id: uuid.UUID | None,
    embedder: Embedder,
    generate: AnswerGenerator,
    ip_address: str,
) -> ChatMessage:
    """Pertanyaan disimpan lebih dulu, dan transaksi ditutup selama jawaban disusun.

    Pemanggil wajib commit, termasuk saat gagal, agar audit tersimpan.
    """
    user_id = current.user.user_id
    _check_limits(db, user_id)
    message = history_service.add_question(db, user_id, history_id, question)
    if message is None:
        raise HistoryNotFoundError
    history_id, message_id = message.history_id, message.message_id
    hits = _retrieve(db, user_id, question, embedder)
    db.commit()

    started = time.monotonic()
    answer = None if hits is None else _generate(generate, question, hits)
    elapsed_ms = round((time.monotonic() - started) * 1000)

    _record_query(db, current, question, answer, ip_address)
    if answer is None:
        raise QuestionFailedError(history_id, message_id)
    message = history_service.save_answer(db, message_id, answer, elapsed_ms)
    if message is None:
        raise HistoryNotFoundError
    return message


def _check_limits(db: Session, user_id: uuid.UUID) -> None:
    """Kunci per pengguna mencegah lonjakan paralel lolos sebelum pertanyaan tercatat."""
    db.execute(select(func.pg_advisory_xact_lock(func.hashtextextended(f"chat:{user_id}", 0))))
    settings = get_settings()
    window = timedelta(seconds=settings.llm_timeout_seconds + 30)
    in_flight = db.scalar(
        select(func.count())
        .select_from(ChatMessage)
        .join(ChatHistory, ChatHistory.history_id == ChatMessage.history_id)
        .where(
            ChatHistory.user_id == user_id,
            ChatMessage.answer_text.is_(None),
            ChatMessage.created_at > func.clock_timestamp() - window,
        )
    )
    if in_flight >= MAX_IN_FLIGHT:
        raise TooManyQuestionsError(
            "Masih ada pertanyaan yang sedang diproses. Coba lagi sebentar."
        )
    asked = db.scalar(
        select(func.count())
        .select_from(AuditLog)
        .where(
            AuditLog.user_id == user_id,
            AuditLog.action == AuditAction.QUERY,
            AuditLog.created_at > func.now() - timedelta(hours=1),
        )
    )
    if asked >= settings.max_questions_per_hour:
        raise TooManyQuestionsError("Batas pertanyaan per jam tercapai. Coba lagi nanti.")


def _retrieve(
    db: Session, user_id: uuid.UUID, question: str, embedder: Embedder
) -> list[Hit] | None:
    try:
        with db.begin_nested():
            return retrieval_service.retrieve(db, user_id, question, embedder)
    except Exception as error:
        logger.error("Galat %s saat mencari dokumen", type(error).__name__)
    return None


def _generate(generate: AnswerGenerator, question: str, hits: list[Hit]) -> Answer | None:
    try:
        return generate(question, hits)
    except AnswerUnavailableError:
        logger.warning("Layanan jawaban tidak tersedia")
    except Exception as error:
        logger.error("Galat %s saat menyusun jawaban", type(error).__name__)
    return None


def _record_query(
    db: Session, current: CurrentUser, question: str, answer: Answer | None, ip_address: str
) -> None:
    """NFR-SEC-007 dan NFR-SEC-008: teks kueri dan dokumen yang disajikan."""
    names = [source.document_name for source in answer.sources] if answer else []
    audit_service.record(
        db,
        AuditAction.QUERY,
        _status(answer),
        detail=question,
        ip_address=ip_address,
        user=current.user,
        documents=list(dict.fromkeys(names)),
    )


def _status(answer: Answer | None) -> AuditStatus:
    if answer is None:
        return AuditStatus.GAGAL
    return AuditStatus.BERHASIL if answer.found else AuditStatus.WARNING


def delete_history(
    db: Session, current: CurrentUser, history_id: uuid.UUID, ip_address: str
) -> None:
    if not history_service.delete_history(db, history_id, current.user.user_id):
        raise HistoryNotFoundError
    audit_service.record(
        db,
        AuditAction.CHAT_DELETED,
        AuditStatus.BERHASIL,
        detail=f"Percakapan {history_id} dihapus",
        ip_address=ip_address,
        user=current.user,
    )
