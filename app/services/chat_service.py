"""Alur tanya jawab (UC-04) dan penghapusan percakapan."""

import logging
import time
import uuid
from dataclasses import dataclass

from sqlalchemy.orm import Session

from app.models import AuditStatus, ChatMessage
from app.services import audit_service, history_service
from app.services.audit_service import AuditAction
from app.services.auth_service import CurrentUser
from app.services.rag_service import Answer, AnswerGenerator, AnswerUnavailableError

logger = logging.getLogger(__name__)


class HistoryNotFoundError(Exception):
    pass


@dataclass
class QuestionFailedError(Exception):
    history_id: uuid.UUID
    message_id: uuid.UUID


def ask(
    db: Session,
    current: CurrentUser,
    question: str,
    history_id: uuid.UUID | None,
    generate: AnswerGenerator,
    ip_address: str,
) -> ChatMessage:
    """Pertanyaan disimpan lebih dulu, dan transaksi ditutup selama jawaban disusun.

    Pemanggil wajib commit, termasuk saat gagal, agar audit tersimpan.
    """
    user_id = current.user.user_id
    message = history_service.add_question(db, user_id, history_id, question)
    if message is None:
        raise HistoryNotFoundError
    history_id, message_id = message.history_id, message.message_id
    db.commit()

    started = time.monotonic()
    answer = _generate(generate, question, user_id)
    elapsed_ms = round((time.monotonic() - started) * 1000)

    _record_query(db, current, question, answer, ip_address)
    if answer is None:
        raise QuestionFailedError(history_id, message_id)
    message = history_service.save_answer(db, message_id, answer, elapsed_ms)
    if message is None:
        raise HistoryNotFoundError
    return message


def _generate(generate: AnswerGenerator, question: str, user_id: uuid.UUID) -> Answer | None:
    try:
        return generate(question, user_id)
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
        AuditStatus.BERHASIL if answer else AuditStatus.GAGAL,
        detail=question,
        ip_address=ip_address,
        user=current.user,
        documents=list(dict.fromkeys(names)),
    )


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
