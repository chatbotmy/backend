"""Akun karyawan. Akun administrator dan auditor tidak dapat dikelola dari sini."""

import uuid
from collections.abc import Sequence

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session, contains_eager

from app.core.exceptions import AppError, ConflictError, InvalidInputError, NotFoundError
from app.core.security import hash_password
from app.models import AuditStatus, User, UserType
from app.schemas.admin import EmployeeCreateRequest, EmployeeUpdateRequest
from app.services import audit_service, auth_service, constraints
from app.services.audit_service import AuditAction
from app.services.auth_service import CurrentUser

IS_EMPLOYEE = (User.user_type == UserType.KARYAWAN, User.deleted_at.is_(None))


def list_employees(
    db: Session,
    *,
    search: str,
    role_id: int | None,
    is_active: bool | None,
    limit: int,
    offset: int,
) -> tuple[Sequence[User], int]:
    conditions = list(IS_EMPLOYEE)
    if search:
        columns = (User.full_name, User.username, User.email, User.department)
        conditions.append(or_(*(column.icontains(search, autoescape=True) for column in columns)))
    if role_id is not None:
        conditions.append(User.role_id == role_id)
    if is_active is not None:
        conditions.append(User.is_active == is_active)
    items = db.scalars(
        select(User)
        .join(User.role)
        .options(contains_eager(User.role))
        .where(*conditions)
        .order_by(func.lower(User.full_name), User.user_id)
        .limit(limit)
        .offset(offset)
    ).all()
    return items, db.scalar(select(func.count()).select_from(User).where(*conditions))


def _known_errors() -> dict[str, AppError]:
    return {
        "users_username_key": ConflictError("Username sudah dipakai.", "username"),
        "users_email_key": ConflictError("Email sudah dipakai.", "email"),
        "users_role_id_fkey": InvalidInputError("Peran tidak ditemukan.", "roleId"),
    }


def add_employee(
    db: Session, current: CurrentUser, body: EmployeeCreateRequest, ip_address: str
) -> User:
    user = User(
        username=body.username,
        password_hash=hash_password(body.password.get_secret_value()),
        full_name=body.name,
        email=body.email,
        department=body.department or None,
        user_type=UserType.KARYAWAN,
        role_id=body.role_id,
    )
    with constraints.translate(db, _known_errors()):
        db.add(user)
    audit_service.record(
        db,
        AuditAction.USER_CREATED,
        AuditStatus.BERHASIL,
        detail=f"Akun {user.username}, peran {user.role.role_name}",
        ip_address=ip_address,
        user=current.user,
    )
    return user


def _lock_employee(db: Session, user_id: uuid.UUID) -> User:
    user = db.scalar(
        select(User)
        .where(User.user_id == user_id, *IS_EMPLOYEE)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if user is None:
        raise NotFoundError("Karyawan tidak ditemukan.")
    return user


def _describe_changes(user: User, body: EmployeeUpdateRequest, is_active: bool) -> str:
    """Isi nama, email, dan departemen tidak disalin, karena audit tidak dapat dihapus."""
    changes = {
        "nama": user.full_name != body.name,
        "email": user.email != body.email,
        "departemen": user.department != (body.department or None),
        "peran": user.role_id != body.role_id,
        "status": user.is_active != is_active,
    }
    return ", ".join(name for name, changed in changes.items() if changed) or "-"


def update_employee(
    db: Session,
    current: CurrentUser,
    user_id: uuid.UUID,
    body: EmployeeUpdateRequest,
    ip_address: str,
) -> User:
    user = _lock_employee(db, user_id)
    is_active = body.status == "Aktif"
    changes = _describe_changes(user, body, is_active)
    old_role = user.role.role_name
    with constraints.translate(db, _known_errors()):
        user.full_name = body.name
        user.email = body.email
        user.department = body.department or None
        user.role_id = body.role_id
        user.is_active = is_active
    if not is_active:
        auth_service.revoke_all_sessions(db, user_id)
    db.refresh(user)
    audit_service.record(
        db,
        AuditAction.USER_UPDATED,
        AuditStatus.BERHASIL,
        detail=f"Akun {user.username}, peran {old_role} menjadi {user.role.role_name}, "
        f"status {body.status}, diubah: {changes}",
        ip_address=ip_address,
        user=current.user,
    )
    return user


def delete_employee(db: Session, current: CurrentUser, user_id: uuid.UUID, ip_address: str) -> None:
    user = _lock_employee(db, user_id)
    orig_username = user.username
    short_id = user.user_id.hex[:8]
    user.username = f"deleted_{short_id}_{user.username}"[:100]
    user.email = f"deleted_{short_id}_{user.email}"[:254]
    user.is_active = False
    user.deleted_at = func.clock_timestamp()
    auth_service.revoke_all_sessions(db, user_id)
    audit_service.record(
        db,
        AuditAction.USER_DELETED,
        AuditStatus.BERHASIL,
        detail=f"Akun {orig_username}",
        ip_address=ip_address,
        user=current.user,
    )
