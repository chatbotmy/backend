"""Dokumen sumber pengetahuan (UC-08, FR-ADMIN-003)."""

from collections.abc import Sequence

from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from app.models import Document, DocumentClassification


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
