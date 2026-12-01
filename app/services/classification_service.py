"""Klasifikasi dokumen. Dipakai juga sebagai izin akses pada peran (FR-ADMIN-001)."""

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import (
    DocumentClassification,
    document_classification_map,
)


def list_classifications(db: Session) -> list[tuple[DocumentClassification, int]]:
    counts = (
        select(document_classification_map.c.classification_id, func.count().label("total"))
        .group_by(document_classification_map.c.classification_id)
        .subquery()
    )
    rows = db.execute(
        select(DocumentClassification, func.coalesce(counts.c.total, 0))
        .outerjoin(counts, counts.c.classification_id == DocumentClassification.classification_id)
        .order_by(DocumentClassification.classification_id)
    )
    return [(row, total) for row, total in rows]
