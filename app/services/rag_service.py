"""Penyusun jawaban (DPPL M-003 RAGModel). Fase ini masih memakai jawaban sementara."""

import uuid
from collections.abc import Callable
from dataclasses import dataclass
from decimal import Decimal

from app.core.config import get_settings

STUB_ANSWER = (
    "[Jawaban sementara] Pertanyaan Anda sudah diterima dan disimpan. "
    "Pencarian dokumen dan model AI belum terhubung, sehingga belum ada jawaban sebenarnya."
)


class AnswerUnavailableError(Exception):
    pass


@dataclass(frozen=True)
class Source:
    chunk_id: uuid.UUID
    document_name: str
    similarity_score: Decimal


@dataclass(frozen=True)
class Answer:
    text: str
    sources: tuple[Source, ...] = ()


AnswerGenerator = Callable[[str, uuid.UUID], Answer]


def generate_answer(question: str, user_id: uuid.UUID) -> Answer:
    """Dipanggil tanpa transaksi database terbuka, karena LLM dapat berjalan lama."""
    if get_settings().is_production:
        raise AnswerUnavailableError
    return Answer(STUB_ANSWER)


def get_answer_generator() -> AnswerGenerator:
    return generate_answer
