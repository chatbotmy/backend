"""Bentuk request dan response percakapan, mengikuti chatStore di frontend."""

import unicodedata
import uuid
from datetime import datetime
from typing import Annotated, Literal

from pydantic import AfterValidator, StringConstraints

from app.models import ChatHistory, ChatMessage, FeedbackRating
from app.schemas.auth import CamelModel

MAX_QUESTION_LENGTH = 2000
REMOVED_CATEGORIES = {"Cc", "Cf", "Cs"}
RATINGS = {"up": FeedbackRating.LIKE, "down": FeedbackRating.DISLIKE}
RATING_NAMES = {rating: name for name, rating in RATINGS.items()}

Rating = Literal["up", "down"]


def clean_question(value: str) -> str:
    """Membuang karakter kontrol dan tak terlihat (DPPL 3.4 langkah 3)."""
    cleaned = "".join(
        char
        for char in value
        if char in "\n\t" or unicodedata.category(char) not in REMOVED_CATEGORIES
    ).strip()
    if not cleaned:
        raise ValueError("Pertanyaan kosong")
    return cleaned


class QuestionRequest(CamelModel):
    question: Annotated[
        str,
        StringConstraints(strip_whitespace=True, max_length=MAX_QUESTION_LENGTH),
        AfterValidator(clean_question),
    ]
    history_id: uuid.UUID | None = None


class FeedbackRequest(CamelModel):
    rating: Rating | None


class FeedbackResponse(CamelModel):
    message_id: uuid.UUID
    feedback: Rating | None


class SourceResponse(CamelModel):
    document_name: str
    similarity_score: float | None


class ChatMessageResponse(CamelModel):
    message_id: uuid.UUID
    question: str
    answer: str | None
    feedback: Rating | None
    response_time_ms: int | None
    created_at: datetime
    sources: list[SourceResponse]

    @classmethod
    def from_message(cls, message: ChatMessage) -> "ChatMessageResponse":
        return cls(
            message_id=message.message_id,
            question=message.question_text,
            answer=message.answer_text,
            feedback=RATING_NAMES.get(message.feedback_rating),
            response_time_ms=message.response_time_ms,
            created_at=message.created_at,
            sources=[
                SourceResponse(
                    document_name=source.document_name, similarity_score=source.similarity_score
                )
                for source in message.sources
            ],
        )


class QuestionResponse(CamelModel):
    history_id: uuid.UUID
    message: ChatMessageResponse


class QuestionFailedResponse(CamelModel):
    message: str
    history_id: uuid.UUID
    message_id: uuid.UUID


class HistoryResponse(CamelModel):
    history_id: uuid.UUID
    title: str
    created_at: datetime
    updated_at: datetime

    @classmethod
    def from_history(cls, history: ChatHistory) -> "HistoryResponse":
        return cls(
            history_id=history.history_id,
            title=history.title or "",
            created_at=history.created_at,
            updated_at=history.updated_at,
        )


class HistoryListResponse(CamelModel):
    items: list[HistoryResponse]
    total: int


class HistoryDetailResponse(HistoryResponse):
    messages: list[ChatMessageResponse]
