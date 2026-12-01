"""Akun karyawan. Akun administrator dan auditor tidak dapat dikelola dari sini."""

from collections.abc import Sequence

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session, contains_eager

from app.models import User, UserType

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
