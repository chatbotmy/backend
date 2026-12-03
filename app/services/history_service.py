"""Riwayat percakapan (DPPL M-004 HistoryModel). Setiap query dibatasi pada pemiliknya."""

import uuid
from collections.abc import Sequence

from sqlalchemy import ColumnElement, and_, delete, func, insert, select, update
from sqlalchemy.orm import Session, selectinload

from app.models import ChatHistory, ChatMessage, DocumentChunk, FeedbackRating, MessageSource
from app.services.rag_service import Answer

TITLE_LENGTH = 50


def _owned(history_id: uuid.UUID, user_id: uuid.UUID) -> ColumnElement[bool]:
    return and_(ChatHistory.history_id == history_id, ChatHistory.user_id == user_id)


def make_title(question: str) -> str:
    return " ".join(question.split())[:TITLE_LENGTH].rstrip()


def list_histories(
    db: Session, user_id: uuid.UUID, limit: int, offset: int
) -> tuple[Sequence[ChatHistory], int]:
    owned = ChatHistory.user_id == user_id
    items = db.scalars(
        select(ChatHistory)
        .where(owned)
        .order_by(ChatHistory.updated_at.desc(), ChatHistory.history_id)
        .limit(limit)
        .offset(offset)
    ).all()
    return items, db.scalar(select(func.count()).select_from(ChatHistory).where(owned))


def get_detail(db: Session, history_id: uuid.UUID, user_id: uuid.UUID) -> ChatHistory | None:
    return db.scalar(
        select(ChatHistory)
        .where(_owned(history_id, user_id))
        .options(selectinload(ChatHistory.messages).selectinload(ChatMessage.sources))
        .execution_options(populate_existing=True)
    )


def add_question(
    db: Session, user_id: uuid.UUID, history_id: uuid.UUID | None, question: str
) -> ChatMessage | None:
    """Menyimpan pertanyaan sebelum dijawab. None jika percakapan bukan milik pengguna."""
    if history_id is None:
        history_id = db.scalar(
            insert(ChatHistory)
            .values(user_id=user_id, title=make_title(question))
            .values(created_at=func.clock_timestamp(), updated_at=func.clock_timestamp())
            .returning(ChatHistory.history_id)
        )
    else:
        history_id = db.scalar(
            update(ChatHistory)
            .where(_owned(history_id, user_id))
            .values(updated_at=func.clock_timestamp())
            .returning(ChatHistory.history_id)
        )
    if history_id is None:
        return None
    message = ChatMessage(
        history_id=history_id, question_text=question, created_at=func.clock_timestamp()
    )
    db.add(message)
    db.flush()
    return message


def save_answer(
    db: Session, message_id: uuid.UUID, answer: Answer, response_time_ms: int
) -> ChatMessage | None:
    """None jika percakapan dihapus selagi jawaban disusun."""
    message = db.scalar(
        update(ChatMessage)
        .where(ChatMessage.message_id == message_id)
        .values(answer_text=answer.text, response_time_ms=response_time_ms)
        .returning(ChatMessage)
    )
    if message is None:
        return None
    existing = _existing_chunks(db, [source.chunk_id for source in answer.sources])
    message.sources = [
        MessageSource(
            chunk_id=source.chunk_id if source.chunk_id in existing else None,
            document_name=source.document_name,
            similarity_score=source.similarity_score,
        )
        for source in answer.sources
    ]
    db.flush()
    return message


def _existing_chunks(db: Session, chunk_ids: list) -> set:
    """Potongan bisa terhapus oleh indeks ulang selagi jawaban disusun. Sitasi tetap disimpan."""
    if not chunk_ids:
        return set()
    return set(
        db.scalars(
            select(DocumentChunk.chunk_id)
            .where(DocumentChunk.chunk_id.in_(chunk_ids))
            .with_for_update(read=True, key_share=True)
        )
    )


def delete_history(db: Session, history_id: uuid.UUID, user_id: uuid.UUID) -> bool:
    deleted = db.scalar(
        delete(ChatHistory).where(_owned(history_id, user_id)).returning(ChatHistory.history_id)
    )
    return deleted is not None


def find_message(db: Session, message_id: uuid.UUID, user_id: uuid.UUID) -> ChatMessage | None:
    return db.scalar(
        select(ChatMessage)
        .join(ChatHistory, ChatHistory.history_id == ChatMessage.history_id)
        .where(ChatMessage.message_id == message_id, ChatHistory.user_id == user_id)
        .with_for_update(of=ChatMessage)
        .execution_options(populate_existing=True)
    )


def set_feedback(message: ChatMessage, rating: FeedbackRating | None) -> None:
    message.feedback_rating = rating
    message.feedback_timestamp = func.clock_timestamp() if rating else None
