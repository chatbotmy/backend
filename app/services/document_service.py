"""Dokumen sumber pengetahuan (UC-08, FR-ADMIN-003)."""

import uuid
from collections.abc import Sequence
from pathlib import Path

from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from app.core.exceptions import NotFoundError
from app.models import AuditStatus, Document, DocumentClassification
from app.services import audit_service, classification_service, document_storage
from app.services.audit_service import AuditAction
from app.services.auth_service import CurrentUser


def list_documents(
    db: Session, *, search: str, classification_id: int | None, limit: int, offset: int
) -> tuple[Sequence[Document], int]:
    conditions = []
    if search:
        conditions.append(Document.file_name.icontains(search, autoescape=True))
    if classification_id is not None:
        wanted = DocumentClassification.classification_id == classification_id
        conditions.append(Document.classifications.any(wanted))
    items = db.scalars(
        select(Document)
        .options(selectinload(Document.classifications))
        .where(*conditions)
        .order_by(Document.uploaded_at.desc(), Document.document_id)
        .limit(limit)
        .offset(offset)
        .execution_options(populate_existing=True)
    ).all()
    return items, db.scalar(select(func.count()).select_from(Document).where(*conditions))


def add_document(
    db: Session,
    current: CurrentUser,
    *,
    document_id: uuid.UUID,
    name: str,
    file_type: str,
    size: int,
    classifications: list[DocumentClassification],
    ip_address: str,
) -> Document:
    document = Document(
        document_id=document_id,
        file_name=name,
        file_type=file_type,
        file_size_bytes=size,
        storage_path=str(document_id),
        uploaded_by=current.user.user_id,
        uploaded_at=func.clock_timestamp(),
        classifications=classifications,
    )
    db.add(document)
    db.flush()
    names = classification_service.format_names(classifications)
    audit_service.record(
        db,
        AuditAction.DOCUMENT_UPLOADED,
        AuditStatus.BERHASIL,
        detail=f"Dokumen {document_id}, klasifikasi: {names}",
        ip_address=ip_address,
        user=current.user,
        documents=[name],
    )
    return document


def open_document(
    db: Session, current: CurrentUser, document_id: uuid.UUID, ip_address: str
) -> tuple[Document, Path]:
    document = db.get(Document, document_id)
    path = document_storage.get_path(document_id)
    if document is None or not path.is_file():
        raise NotFoundError("Dokumen tidak ditemukan.")
    audit_service.record(
        db,
        AuditAction.DOCUMENT_VIEWED,
        AuditStatus.BERHASIL,
        detail=f"Dokumen {document_id}",
        ip_address=ip_address,
        user=current.user,
        documents=[document.file_name],
    )
    return document, path
