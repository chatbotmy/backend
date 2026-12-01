"""Peran dan izin (UC-07, DPPL M-005 RoleModel)."""

from collections.abc import Sequence

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.core.exceptions import ConflictError
from app.models import AuditStatus, Role
from app.schemas.admin import RoleRequest
from app.services import audit_service, classification_service, constraints
from app.services.audit_service import AuditAction
from app.services.auth_service import CurrentUser


def list_roles(db: Session) -> Sequence[Role]:
    return db.scalars(
        select(Role)
        .options(selectinload(Role.permissions), selectinload(Role.users))
        .order_by(Role.role_id)
        .execution_options(populate_existing=True)
    ).all()


def _duplicate_name() -> dict[str, ConflictError]:
    return {"roles_role_name_key": ConflictError("Nama peran sudah dipakai.", "name")}


def add_role(db: Session, current: CurrentUser, body: RoleRequest, ip_address: str) -> Role:
    permissions = classification_service.get_classifications(db, body.classification_ids)
    with constraints.translate(db, _duplicate_name()):
        role = Role(role_name=body.name, description=body.description, permissions=permissions)
        db.add(role)
    audit_service.record(
        db,
        AuditAction.ROLE_CREATED,
        AuditStatus.BERHASIL,
        detail=f"Peran {body.name}, izin: {classification_service.format_names(permissions)}",
        ip_address=ip_address,
        user=current.user,
    )
    return role
