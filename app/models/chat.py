"""Entity percakapan dan sitasi (Week 5 tabel 2.9 sampai 2.11)."""

import uuid
from decimal import Decimal
from enum import StrEnum

from sqlalchemy import (
    BigInteger,
    ForeignKey,
    Identity,
    Index,
    Numeric,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, CreatedAt, Timestamp, UpdatedAt, UuidPk, pg_enum


class FeedbackRating(StrEnum):
    LIKE = "LIKE"
    DISLIKE = "DISLIKE"


class ChatHistory(Base):
    __tablename__ = "chat_history"

    history_id: Mapped[UuidPk]
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.user_id", ondelete="CASCADE"))
    title: Mapped[str | None] = mapped_column(String(200))
    created_at: Mapped[CreatedAt]
    updated_at: Mapped[UpdatedAt]

    messages: Mapped[list["ChatMessage"]] = relationship(
        cascade="all, delete-orphan",
        passive_deletes=True,
        order_by="(ChatMessage.created_at, ChatMessage.message_id)",
    )


Index("ix_chat_history_user_id_updated_at", ChatHistory.user_id, ChatHistory.updated_at.desc())


class ChatMessage(Base):
    __tablename__ = "chat_messages"

    message_id: Mapped[UuidPk]
    history_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("chat_history.history_id", ondelete="CASCADE"), index=True
    )
    question_text: Mapped[str] = mapped_column(Text)
    answer_text: Mapped[str | None] = mapped_column(Text)
    response_time_ms: Mapped[int | None]
    feedback_rating: Mapped[FeedbackRating | None] = mapped_column(
        pg_enum(FeedbackRating, "feedback_rating")
    )
    feedback_timestamp: Mapped[Timestamp | None]
    created_at: Mapped[CreatedAt] = mapped_column(index=True)

    sources: Mapped[list["MessageSource"]] = relationship(
        cascade="all, delete-orphan", passive_deletes=True, order_by="MessageSource.source_id"
    )


class MessageSource(Base):
    """Sitasi jawaban. Nama dokumen disalin agar tetap ada setelah dokumen dihapus."""

    __tablename__ = "message_sources"
    __table_args__ = (UniqueConstraint("message_id", "chunk_id"),)

    source_id: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    message_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("chat_messages.message_id", ondelete="CASCADE")
    )
    chunk_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("document_chunks.chunk_id", ondelete="SET NULL"), index=True
    )
    document_name: Mapped[str] = mapped_column(String(255))
    similarity_score: Mapped[Decimal | None] = mapped_column(Numeric(5, 4))
