"""Klasifikasi dokumen. Dipakai juga sebagai izin akses pada peran (FR-ADMIN-001)."""

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.exceptions import ConflictError
from app.models import (
    AuditStatus,
    DocumentClassification,
    document_classification_map,
)
from app.schemas.admin import ClassificationRequest
from app.services import audit_service, constraints
from app.services.audit_service import AuditAction
from app.services.auth_service import CurrentUser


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


def add_classification(
    db: Session, current: CurrentUser, body: ClassificationRequest, ip_address: str
) -> DocumentClassification:
    row = DocumentClassification(
        name=body.name, description=body.description, level=body.get_level()
    )
    duplicate = ConflictError("Nama klasifikasi sudah dipakai.", "name")
    with constraints.translate(db, {"document_classifications_name_key": duplicate}):
        db.add(row)
    audit_service.record(
        db,
        AuditAction.CLASSIFICATION_CREATED,
        AuditStatus.BERHASIL,
        detail=f"Klasifikasi {row.name}, tingkat {row.level}",
        ip_address=ip_address,
        user=current.user,
    )
    return row
