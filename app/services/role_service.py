"""Peran dan izin (UC-07, DPPL M-005 RoleModel)."""

from collections.abc import Sequence

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.models import Role


def list_roles(db: Session) -> Sequence[Role]:
    return db.scalars(
        select(Role)
        .options(selectinload(Role.permissions), selectinload(Role.users))
        .order_by(Role.role_id)
        .execution_options(populate_existing=True)
    ).all()
