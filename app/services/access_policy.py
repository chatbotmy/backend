"""Aturan akses dokumen (SKPL 4.5.3, NFR-SEC-003).

Pengguna boleh membaca dokumen jika memiliki seluruh klasifikasi CRITICAL pada
dokumen tersebut, dan minimal satu dari klasifikasi lainnya. Dokumen tanpa
klasifikasi tidak dapat dibaca siapa pun. Admin dan auditor tidak memiliki peran,
sehingga tidak pernah mendapat akses.
"""

import uuid

from sqlalchemy import Select, and_, func, select

from app.models import (
    ClassificationLevel,
    DocumentClassification,
    RolePermission,
    User,
    document_classification_map,
)


def accessible_document_ids(user_id: uuid.UUID) -> Select[tuple[uuid.UUID]]:
    """Subquery untuk dipasang pada WHERE, sehingga filter terjadi di database."""
    mapping = document_classification_map.c
    is_critical = DocumentClassification.level == ClassificationLevel.CRITICAL
    is_granted = RolePermission.role_id.is_not(None)
    return (
        select(mapping.document_id)
        .select_from(User)
        .join(document_classification_map, User.role_id.is_not(None))
        .join(
            DocumentClassification,
            DocumentClassification.classification_id == mapping.classification_id,
        )
        .outerjoin(
            RolePermission,
            and_(
                RolePermission.role_id == User.role_id,
                RolePermission.classification_id == mapping.classification_id,
            ),
        )
        .where(User.user_id == user_id, User.is_active, User.deleted_at.is_(None))
        .group_by(mapping.document_id)
        .having(
            func.bool_and(is_granted).filter(is_critical).is_not(False),
            func.bool_or(is_granted).filter(~is_critical).is_not(False),
        )
    )
