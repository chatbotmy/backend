"""Klasifikasi dokumen. Dipakai juga sebagai izin akses pada peran (FR-ADMIN-001)."""

from collections.abc import Sequence

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.exceptions import ConflictError, InvalidInputError, NotFoundError
from app.models import (
    AuditStatus,
    DocumentClassification,
    Role,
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


def delete_classification(
    db: Session, current: CurrentUser, classification_id: int, ip_address: str
) -> None:
    row = db.scalar(
        select(DocumentClassification)
        .where(DocumentClassification.classification_id == classification_id)
        .with_for_update()
    )
    if row is None:
        raise NotFoundError("Klasifikasi tidak ditemukan.")
    used = db.scalar(
        select(func.count())
        .select_from(document_classification_map)
        .where(document_classification_map.c.classification_id == classification_id)
    )
    if used:
        raise ConflictError(f"Klasifikasi masih dipakai {used} dokumen.")
    roles = db.scalars(
        select(Role.role_name)
        .where(Role.permissions.any(DocumentClassification.classification_id == classification_id))
        .order_by(Role.role_name)
    ).all()
    name = row.name
    db.delete(row)
    audit_service.record(
        db,
        AuditAction.CLASSIFICATION_DELETED,
        AuditStatus.BERHASIL,
        detail=f"Klasifikasi {name}, dicabut dari peran: {', '.join(roles) or '-'}",
        ip_address=ip_address,
        user=current.user,
    )


def get_classifications(db: Session, ids: Sequence[int]) -> list[DocumentClassification]:
    """Baris dikunci agar tidak dapat dihapus sampai transaksi selesai."""
    rows = db.scalars(
        select(DocumentClassification)
        .where(DocumentClassification.classification_id.in_(ids))
        .order_by(DocumentClassification.classification_id)
        .with_for_update(read=True, key_share=True)
    ).all()
    if len(rows) != len(set(ids)):
        raise InvalidInputError("Klasifikasi tidak ditemukan.", "classificationIds")
    return list(rows)


def format_names(rows: Sequence[DocumentClassification]) -> str:
    return ", ".join(sorted(row.name for row in rows)) or "-"
