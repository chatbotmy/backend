"""Peran dan izin (UC-07, DPPL M-005 RoleModel)."""

from collections.abc import Sequence

from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from app.core.exceptions import ConflictError, NotFoundError
from app.models import AuditStatus, Role, User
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


def _lock_role(db: Session, role_id: int) -> Role:
    role = db.scalar(
        select(Role)
        .where(Role.role_id == role_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if role is None:
        raise NotFoundError("Peran tidak ditemukan.")
    return role


def update_role(
    db: Session, current: CurrentUser, role_id: int, body: RoleRequest, ip_address: str
) -> Role:
    role = _lock_role(db, role_id)
    permissions = classification_service.get_classifications(db, body.classification_ids)
    old_name, old = role.role_name, classification_service.format_names(role.permissions)
    with constraints.translate(db, _duplicate_name()):
        role.role_name = body.name
        role.description = body.description
        role.permissions = permissions
        role.updated_at = func.clock_timestamp()
    new = classification_service.format_names(permissions)
    audit_service.record(
        db,
        AuditAction.ROLE_UPDATED,
        AuditStatus.BERHASIL,
        detail=f"Peran {old_name} menjadi {body.name}, izin: [{old}] menjadi [{new}]",
        ip_address=ip_address,
        user=current.user,
    )
    return role


def delete_role(db: Session, current: CurrentUser, role_id: int, ip_address: str) -> None:
    role = _lock_role(db, role_id)
    total, deleted = db.execute(
        select(func.count(), func.count(User.deleted_at)).where(User.role_id == role_id)
    ).one()
    if total:
        raise ConflictError(
            f"Peran masih dipakai {total - deleted} akun, dan {deleted} akun yang sudah dihapus."
        )
    name, old = role.role_name, classification_service.format_names(role.permissions)
    db.delete(role)
    audit_service.record(
        db,
        AuditAction.ROLE_DELETED,
        AuditStatus.BERHASIL,
        detail=f"Peran {name}, izin: {old}",
        ip_address=ip_address,
        user=current.user,
    )
