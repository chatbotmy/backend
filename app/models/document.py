"""Entity dokumen dan indeks pengetahuan (Week 5 tabel 2.6 sampai 2.8)."""

import uuid
from enum import StrEnum

from pgvector.sqlalchemy import Vector
from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    Column,
    ForeignKey,
    String,
    Table,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.access import DocumentClassification
from app.models.base import Base, CreatedAt, Timestamp, UuidPk, pg_enum

# Dimensi paraphrase-multilingual-mpnet-base-v2. Mengganti model dengan
# dimensi berbeda memerlukan migrasi dan indeks ulang seluruh dokumen.
EMBEDDING_DIMENSION = 768


class IndexStatus(StrEnum):
    PENDING = "PENDING"
    INDEXING = "INDEXING"
    INDEXED = "INDEXED"
    FAILED = "FAILED"


class JobStatus(StrEnum):
    RUNNING = "RUNNING"
    SUCCESS = "SUCCESS"
    FAILED = "FAILED"


document_classification_map = Table(
    "document_classification_map",
    Base.metadata,
    Column(
        "document_id",
        ForeignKey("documents.document_id", ondelete="CASCADE"),
        primary_key=True,
    ),
    Column(
        "classification_id",
        ForeignKey("document_classifications.classification_id", ondelete="RESTRICT"),
        primary_key=True,
        index=True,
    ),
)


class Document(Base):
    __tablename__ = "documents"
    __table_args__ = (CheckConstraint("file_size_bytes >= 0", name="chk_documents_size"),)

    document_id: Mapped[UuidPk]
    file_name: Mapped[str] = mapped_column(String(255))
    file_type: Mapped[str] = mapped_column(String(10))
    file_size_bytes: Mapped[int] = mapped_column(BigInteger)
    storage_path: Mapped[str] = mapped_column(String(500))
    uploaded_by: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.user_id", ondelete="SET NULL"), index=True
    )
    index_status: Mapped[IndexStatus] = mapped_column(
        pg_enum(IndexStatus, "index_status"),
        server_default=IndexStatus.PENDING.value,
        index=True,
    )
    indexed_at: Mapped[Timestamp | None]
    uploaded_at: Mapped[CreatedAt]

    classifications: Mapped[list[DocumentClassification]] = relationship(
        secondary=document_classification_map, passive_deletes=True
    )
    chunks: Mapped[list["DocumentChunk"]] = relationship(
        back_populates="document", cascade="all, delete-orphan", passive_deletes=True
    )


class DocumentChunk(Base):
    __tablename__ = "document_chunks"
    __table_args__ = (UniqueConstraint("document_id", "chunk_index"),)

    chunk_id: Mapped[UuidPk]
    document_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("documents.document_id", ondelete="CASCADE")
    )
    chunk_index: Mapped[int]
    chunk_text: Mapped[str] = mapped_column(Text)
    token_count: Mapped[int | None]
    embedding: Mapped[list[float] | None] = mapped_column(Vector(EMBEDDING_DIMENSION))
    embedding_model: Mapped[str | None] = mapped_column(String(100))

    document: Mapped[Document] = relationship(back_populates="chunks")


class IndexJob(Base):
    __tablename__ = "index_jobs"

    job_id: Mapped[UuidPk]
    triggered_by: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.user_id", ondelete="SET NULL"), index=True
    )
    status: Mapped[JobStatus] = mapped_column(
        pg_enum(JobStatus, "job_status"), server_default=JobStatus.RUNNING.value, index=True
    )
    documents_processed: Mapped[int] = mapped_column(server_default="0")
    error_message: Mapped[str | None] = mapped_column(Text)
    started_at: Mapped[CreatedAt]
    finished_at: Mapped[Timestamp | None]
