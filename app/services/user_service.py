"""Akun karyawan. Akun administrator dan auditor tidak dapat dikelola dari sini."""

from collections.abc import Sequence

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session, contains_eager

from app.core.exceptions import AppError, ConflictError, InvalidInputError
from app.core.security import hash_password
from app.models import AuditStatus, User, UserType
from app.schemas.admin import EmployeeCreateRequest
from app.services import audit_service, constraints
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
