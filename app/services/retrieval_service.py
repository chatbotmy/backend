"""Pencarian potongan dokumen. Filter hak akses berada di WHERE, sebelum urutan kemiripan."""

import uuid
from dataclasses import dataclass

from sqlalchemy import select, tuple_
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models import Document, DocumentChunk
from app.services.access_policy import accessible_document_ids
from app.services.embedding import Embedder


@dataclass(frozen=True)
class Hit:
    chunk_id: uuid.UUID
    document_name: str
    similarity: float
    context: str


def retrieve(db: Session, user_id: uuid.UUID, question: str, embedder: Embedder) -> list[Hit]:
    settings = get_settings()
    distance = DocumentChunk.embedding.cosine_distance(embedder.embed([question])[0])
    rows = db.execute(
        select(
            DocumentChunk.chunk_id,
            DocumentChunk.document_id,
            DocumentChunk.chunk_index,
            DocumentChunk.chunk_text,
            Document.file_name,
            (1 - distance).label("similarity"),
        )
        .join(Document, Document.document_id == DocumentChunk.document_id)
        .where(
            DocumentChunk.document_id.in_(accessible_document_ids(user_id)),
            DocumentChunk.embedding_model == embedder.model_name,
            DocumentChunk.embedding.is_not(None),
        )
        .order_by(distance, DocumentChunk.chunk_id)
        .limit(settings.retrieval_top_k)
    ).all()
    rows = [row for row in rows if row.similarity >= settings.retrieval_min_similarity]
    neighbours = _neighbours(db, rows)
    return [
        Hit(
            chunk_id=row.chunk_id,
            document_name=row.file_name,
            similarity=float(row.similarity),
            context=" ".join(
                neighbours.get((row.document_id, index), "")
                for index in (row.chunk_index - 1, row.chunk_index, row.chunk_index + 1)
            ).strip(),
        )
        for row in rows
    ]


def _neighbours(db: Session, rows) -> dict[tuple[uuid.UUID, int], str]:
    """Potongan di sebelah hasil ikut dikirim agar LLM mendapat konteks yang cukup."""
    keys = {(row.document_id, row.chunk_index + step) for row in rows for step in (-1, 0, 1)}
    if not keys:
        return {}
    found = db.execute(
        select(
            DocumentChunk.document_id, DocumentChunk.chunk_index, DocumentChunk.chunk_text
        ).where(tuple_(DocumentChunk.document_id, DocumentChunk.chunk_index).in_(keys))
    )
    return {(document_id, index): text for document_id, index, text in found}
